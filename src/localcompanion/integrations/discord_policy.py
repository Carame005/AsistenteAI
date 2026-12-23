"""Reglas del bot de texto. No abren conexión ni leen el token."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

from localcompanion.core.paths import writable_root
from localcompanion.core.state_files import read_json

logger = logging.getLogger(__name__)

CHANNELS_PATH = Path("data/discord_channels.json")
DISCORD_LIMIT = 2000
INCOMING_TEXT_LIMIT = 1500
RATE_LIMIT_COUNT = 5
RATE_LIMIT_WINDOW_SECONDS = 60.0


@dataclass(frozen=True)
class DiscordAccess:
    channel_ids: frozenset[str]
    allow_owner_dm: bool = True


@dataclass(frozen=True)
class IncomingDiscordMessage:
    author_id: str
    author_is_bot: bool
    channel_id: str
    parent_channel_id: str
    is_dm: bool
    mentions_bot: bool
    content: str
    bot_user_id: str


def ensure_channel_slot() -> Path:
    path = writable_root() / CHANNELS_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(
            json.dumps({"channel_ids": [], "allow_owner_dm": True}, indent=2) + "\n",
            encoding="utf-8",
        )
    return path


def load_access(path: Path | None = None) -> DiscordAccess:
    target = path or ensure_channel_slot()
    raw = read_json(target)
    if not isinstance(raw, dict):
        return DiscordAccess(channel_ids=frozenset())
    ids = raw.get("channel_ids", [])
    if not isinstance(ids, list):
        ids = []
    channel_ids = frozenset(str(item).strip() for item in ids if str(item).strip().isdigit())
    allow = raw.get("allow_owner_dm", True)
    return DiscordAccess(channel_ids=channel_ids, allow_owner_dm=bool(allow))


def ignore_reason(
    message: IncomingDiscordMessage,
    access: DiscordAccess,
    *,
    owner_discord_id: str,
    paused: bool,
) -> str:
    """Motivo por el que el bot no atiende el mensaje. Vacío si debe atenderlo."""
    if paused:
        return "paused"
    if message.author_is_bot:
        return "bot_author"
    if not message.content.strip():
        return "empty"
    if message.is_dm:
        if not access.allow_owner_dm:
            return "dm_disabled"
        if not owner_discord_id:
            return "owner_not_linked"
        if message.author_id != owner_discord_id:
            return "dm_not_owner"
        return ""
    if not message.mentions_bot:
        return "no_mention"
    allowed = access.channel_ids
    if message.channel_id in allowed or (
        bool(message.parent_channel_id) and message.parent_channel_id in allowed
    ):
        return ""
    return "channel_not_allowed"


def accepts_message(
    message: IncomingDiscordMessage,
    access: DiscordAccess,
    *,
    owner_discord_id: str,
    paused: bool,
) -> bool:
    """Acepta una mención en un canal autorizado, o un DM del propietario vinculado."""
    return not ignore_reason(
        message,
        access,
        owner_discord_id=owner_discord_id,
        paused=paused,
    )


def clean_mention(content: str, bot_user_id: str) -> str:
    text = content.replace(f"<@{bot_user_id}>", " ").replace(f"<@!{bot_user_id}>", " ")
    return " ".join(text.split())


def consent_command(text: str) -> str:
    """Devuelve accept, decline, forget o vacío si no es una orden de memoria."""
    normalized = " ".join(text.casefold().replace(".", " ").replace("!", " ").split())
    if normalized in {"acepto memoria", "acepto la memoria"}:
        return "accept"
    if normalized in {"no guardes mi memoria", "no guardes memoria"}:
        return "decline"
    if normalized in {"borra mi memoria", "borra mi memoria por favor"}:
        return "forget"
    return ""


def clip_incoming_text(text: str, limit: int = INCOMING_TEXT_LIMIT) -> str:
    cleaned = " ".join(text.split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def split_discord_text(text: str, limit: int = DISCORD_LIMIT) -> list[str]:
    remaining = text.strip()
    if not remaining:
        return []
    chunks: list[str] = []
    while remaining:
        if len(remaining) <= limit:
            chunks.append(remaining)
            break
        cut = remaining.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = remaining.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        chunks.append(remaining[:cut].strip())
        remaining = remaining[cut:].strip()
    return [chunk for chunk in chunks if chunk]
