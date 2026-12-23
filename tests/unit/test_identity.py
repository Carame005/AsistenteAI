"""Pruebas de identidad, permisos y secretos locales."""

from __future__ import annotations

from pathlib import Path

from localcompanion.users.discord_oauth import DiscordLinkError, prepare_oauth
from localcompanion.users.identity import OWNER_ID, IdentityStore
from localcompanion.users.permissions import (
    can_link_discord,
    can_see_owner_profile,
    can_use_persistent_memory,
)
from localcompanion.users.secrets import (
    bot_token,
    bot_token_configured,
    ensure_secret_slots,
    read_secret,
)


def test_desktop_local_is_the_owner(tmp_path: Path) -> None:
    store = IdentityStore(tmp_path / "users.json")
    owner = store.resolve("desktop", "local")
    assert owner.internal_id == OWNER_ID
    assert owner.display_name == "Carlos"
    assert can_use_persistent_memory(owner)
    assert can_see_owner_profile(owner)
    assert can_link_discord(owner)
    saved = (tmp_path / "users.json").read_text(encoding="utf-8")
    assert OWNER_ID in saved
    assert "temp_" not in saved


def test_unknown_discord_user_is_temporary(tmp_path: Path) -> None:
    store = IdentityStore(tmp_path / "users.json")
    guest = store.resolve("discord", "123456789")
    assert guest.temporary
    assert guest.role == "guest"
    assert not can_use_persistent_memory(guest)
    assert not can_see_owner_profile(guest)
    again = store.resolve("discord", "123456789")
    assert again.internal_id == guest.internal_id
    saved = (tmp_path / "users.json").read_text(encoding="utf-8")
    assert "123456789" not in saved


def test_discord_link_requires_verified_account(tmp_path: Path) -> None:
    store = IdentityStore(tmp_path / "users.json")
    try:
        store.link_discord("123456789", verified=False)
    except ValueError as exc:
        assert "verificada" in str(exc)
    else:
        raise AssertionError("un ID sin verificar no debe vincularse")
    store.link_discord("123456789", verified=True)
    linked = store.resolve("discord", "123456789")
    assert linked.internal_id == OWNER_ID
    assert not linked.temporary
    reloaded = IdentityStore(tmp_path / "users.json")
    assert reloaded.resolve("discord", "123456789").internal_id == OWNER_ID


def test_corrupt_identity_is_quarantined(tmp_path: Path) -> None:
    path = tmp_path / "users.json"
    path.write_text("{no", encoding="utf-8")
    store = IdentityStore(path)
    assert store.owner().internal_id == OWNER_ID
    assert path.with_name("users.json.bak").is_file()


def test_placeholder_comment_is_not_a_secret(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr("localcompanion.users.secrets.writable_root", lambda: tmp_path)
    monkeypatch.delenv("LOCALCOMPANION_DISCORD_BOT_TOKEN", raising=False)
    ensure_secret_slots()
    token_path = tmp_path / "data" / "discord_bot_token.txt"
    assert token_path.is_file()
    assert not bot_token_configured()
    token_path.write_text(
        "# comentario\nbot-token-de-prueba\n",
        encoding="utf-8",
    )
    assert bot_token() == "bot-token-de-prueba"
    assert read_secret(token_path) == "bot-token-de-prueba"


def test_oauth_prepare_uses_identify_and_pkce(monkeypatch) -> None:
    monkeypatch.setattr(
        "localcompanion.users.discord_oauth.oauth_client_id",
        lambda: "123456789012345678",
    )
    url, state, verifier = prepare_oauth()
    assert url.startswith("https://discord.com/oauth2/authorize?")
    assert "scope=identify" in url
    assert "code_challenge_method=S256" in url
    assert "redirect_uri=" in url
    assert state
    assert len(verifier) >= 43


def test_oauth_without_client_id_does_not_start(monkeypatch) -> None:
    monkeypatch.setattr("localcompanion.users.discord_oauth.oauth_client_id", lambda: "")
    try:
        prepare_oauth()
    except DiscordLinkError as exc:
        assert "discord_client_id.txt" in str(exc)
    else:
        raise AssertionError("sin Client ID no debe prepararse OAuth2")


def test_oauth_rejects_a_client_id_that_is_not_numeric(monkeypatch) -> None:
    monkeypatch.setattr(
        "localcompanion.users.discord_oauth.oauth_client_id",
        lambda: "token.con.puntos",
    )
    try:
        prepare_oauth()
    except DiscordLinkError as exc:
        assert "número de la aplicación" in str(exc)
    else:
        raise AssertionError("un Client ID que no es numérico no debe abrir Discord")


def test_gitignore_names_discord_secrets() -> None:
    text = Path(".gitignore").read_text(encoding="utf-8")
    assert "data/discord_bot_token.txt" in text
    assert "data/discord_client_id.txt" in text
    assert "data/discord_client_secret.txt" in text
    assert "data/users.json" in text
