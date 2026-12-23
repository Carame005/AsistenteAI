"""Pruebas del bot de texto sin conectar Discord."""

from __future__ import annotations

import asyncio
from pathlib import Path

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import AIResponseCompleted, BaseEvent, EventType, UserMessage
from localcompanion.integrations.discord_policy import (
    DiscordAccess,
    IncomingDiscordMessage,
    accepts_message,
    clean_mention,
    ignore_reason,
    load_access,
    split_discord_text,
)
from localcompanion.integrations.discord_text import DiscordTextBot
from localcompanion.users.identity import IdentityStore


def _incoming(**changes: object) -> IncomingDiscordMessage:
    data = {
        "author_id": "42",
        "author_is_bot": False,
        "channel_id": "100",
        "parent_channel_id": "",
        "is_dm": False,
        "mentions_bot": True,
        "content": "<@7> hola",
        "bot_user_id": "7",
    }
    data.update(changes)
    return IncomingDiscordMessage(**data)  # type: ignore[arg-type]


def test_guild_message_needs_mention_and_allowed_channel() -> None:
    access = DiscordAccess(channel_ids=frozenset({"100"}))
    assert accepts_message(_incoming(), access, owner_discord_id="", paused=False)
    assert not accepts_message(
        _incoming(mentions_bot=False),
        access,
        owner_discord_id="",
        paused=False,
    )
    assert not accepts_message(
        _incoming(channel_id="999"),
        access,
        owner_discord_id="",
        paused=False,
    )
    assert accepts_message(
        _incoming(channel_id="555", parent_channel_id="100"),
        access,
        owner_discord_id="",
        paused=False,
    )


def test_dm_only_for_linked_owner() -> None:
    access = DiscordAccess(channel_ids=frozenset(), allow_owner_dm=True)
    dm = _incoming(is_dm=True, mentions_bot=False, channel_id="dm")
    assert not accepts_message(dm, access, owner_discord_id="", paused=False)
    assert accepts_message(dm, access, owner_discord_id="42", paused=False)
    assert not accepts_message(
        _incoming(is_dm=True, author_id="99", mentions_bot=False),
        access,
        owner_discord_id="42",
        paused=False,
    )


def test_ignore_reason_explains_the_rejection() -> None:
    access = DiscordAccess(channel_ids=frozenset({"100"}))
    assert ignore_reason(_incoming(), access, owner_discord_id="", paused=False) == ""
    assert (
        ignore_reason(_incoming(channel_id="999"), access, owner_discord_id="", paused=False)
        == "channel_not_allowed"
    )
    assert (
        ignore_reason(
            _incoming(is_dm=True, mentions_bot=False),
            access,
            owner_discord_id="",
            paused=False,
        )
        == "owner_not_linked"
    )


def test_paused_or_bot_author_is_ignored() -> None:
    access = DiscordAccess(channel_ids=frozenset({"100"}))
    assert not accepts_message(_incoming(), access, owner_discord_id="", paused=True)
    assert not accepts_message(
        _incoming(author_is_bot=True),
        access,
        owner_discord_id="",
        paused=False,
    )


def test_clean_mention_and_split() -> None:
    assert clean_mention("<@7>  hola  airi", "7") == "hola airi"
    chunks = split_discord_text("a" * 10, limit=4)
    assert chunks == ["a" * 4, "a" * 4, "a" * 2]


def test_channel_file_ignores_invalid_ids(tmp_path: Path) -> None:
    path = tmp_path / "discord_channels.json"
    path.write_text(
        '{"channel_ids": ["123", "no", 456], "allow_owner_dm": false}', encoding="utf-8"
    )
    access = load_access(path)
    assert access.channel_ids == frozenset({"123", "456"})
    assert access.allow_owner_dm is False


async def test_missing_token_does_not_start_client(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("localcompanion.integrations.discord_text.bot_token", lambda: "")
    bus = EventBus()
    bus.start()
    bot = DiscordTextBot(bus, IdentityStore(tmp_path / "users.json"))
    bot.start()
    try:
        assert bot._task is None
    finally:
        await bot.close()
        await bus.close()


async def test_discord_reply_goes_back_to_the_channel(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("localcompanion.integrations.discord_text.bot_token", lambda: "")
    bus = EventBus()
    bus.start()
    bot = DiscordTextBot(bus, IdentityStore(tmp_path / "users.json"))
    bot.start()
    sent: list[str] = []

    class Channel:
        async def send(self, text: str) -> None:
            sent.append(text)

    bot._channels["100"] = Channel()
    try:
        await bus.publish(
            AIResponseCompleted(
                source="test",
                request_id="1",
                text="respuesta",
                platform="discord",
                user_id="42",
                channel_id="100",
            )
        )
        await asyncio.sleep(0)
        assert sent[0].startswith("respuesta")
        assert "acepto memoria" in sent[0]
        await bus.publish(
            AIResponseCompleted(
                source="test",
                request_id="2",
                text="escritorio",
                platform="desktop",
            )
        )
        await asyncio.sleep(0)
        assert len(sent) == 1
    finally:
        await bot.close()
        await bus.close()


async def test_queued_discord_message_waits_until_idle(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("localcompanion.integrations.discord_text.bot_token", lambda: "")
    bus = EventBus()
    bus.start()
    busy = {"value": True}
    bot = DiscordTextBot(
        bus,
        IdentityStore(tmp_path / "users.json"),
        is_busy=lambda: busy["value"],
    )
    bot.start()
    received: list[UserMessage] = []
    done = asyncio.Event()

    async def on_user(event: BaseEvent) -> None:
        assert isinstance(event, UserMessage)
        received.append(event)
        done.set()

    bus.subscribe(EventType.USER_MESSAGE, on_user)
    bot._queue.append(
        UserMessage(
            source="discord",
            text="hola",
            platform="discord",
            user_id="42",
            channel_id="100",
        )
    )
    try:
        await bot._flush()
        assert received == []
        busy["value"] = False
        await bus.publish(
            AIResponseCompleted(source="test", request_id="1", text="ok", platform="desktop")
        )
        async with asyncio.timeout(1):
            await done.wait()
        assert received[0].platform == "discord"
        assert received[0].user_id == "42"
    finally:
        await bot.close()
        await bus.close()


async def test_disabled_discord_does_not_reply(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("localcompanion.integrations.discord_text.bot_token", lambda: "")
    bus = EventBus()
    bus.start()
    bot = DiscordTextBot(bus, IdentityStore(tmp_path / "users.json"))
    bot.start()
    sent: list[str] = []

    class Channel:
        async def send(self, text: str) -> None:
            sent.append(text)

    bot._channels["100"] = Channel()
    try:
        await bot.set_enabled(False)
        await bus.publish(
            AIResponseCompleted(
                source="test",
                request_id="1",
                text="no debe salir",
                platform="discord",
                user_id="42",
                channel_id="100",
            )
        )
        await asyncio.sleep(0)
        assert sent == []
        assert bot.enabled is False
    finally:
        await bot.close()
        await bus.close()
