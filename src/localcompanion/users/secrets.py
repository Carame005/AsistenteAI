"""Lectura de secretos locales. Nunca se escriben en el log."""

from __future__ import annotations

import os
from pathlib import Path

from localcompanion.core.paths import writable_root

BOT_TOKEN_FILE = Path("data/discord_bot_token.txt")
CLIENT_ID_FILE = Path("data/discord_client_id.txt")
CLIENT_SECRET_FILE = Path("data/discord_client_secret.txt")

_PLACEHOLDERS = {
    BOT_TOKEN_FILE: "# Pega aquí el token del bot de Discord. Una sola línea, sin comillas.\n",
    CLIENT_ID_FILE: (
        "# Pega aquí el Client ID de la aplicación de Discord, el de la pestaña OAuth2.\n"
        "# No es el ID de tu cuenta ni el token del bot.\n"
    ),
    CLIENT_SECRET_FILE: (
        "# Opcional. Pega aquí el Client Secret si la aplicación de Discord lo pide.\n"
    ),
}


def read_secret(path: Path, env_name: str = "") -> str:
    if env_name:
        value = os.environ.get(env_name, "").strip()
        if value:
            return value
    target = path if path.is_absolute() else writable_root() / path
    if not target.is_file():
        return ""
    for line in target.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if text and not text.startswith("#"):
            return text
    return ""


def bot_token() -> str:
    return read_secret(BOT_TOKEN_FILE, "LOCALCOMPANION_DISCORD_BOT_TOKEN")


def oauth_client_id() -> str:
    return read_secret(CLIENT_ID_FILE, "LOCALCOMPANION_DISCORD_CLIENT_ID")


def oauth_client_secret() -> str:
    return read_secret(CLIENT_SECRET_FILE, "LOCALCOMPANION_DISCORD_CLIENT_SECRET")


def bot_token_configured() -> bool:
    return bool(bot_token())


def ensure_secret_slots() -> None:
    """Crea los archivos vacíos donde se pegarán los secretos. No pisa uno existente."""
    for relative, comment in _PLACEHOLDERS.items():
        path = writable_root() / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            path.write_text(comment, encoding="utf-8")
