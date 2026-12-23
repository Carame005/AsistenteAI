"""Lectura del token del bot. El valor no se registra ni se imprime."""

from __future__ import annotations

import os
from pathlib import Path

TOKEN_FILE = Path("data/discord_bot_token.txt")


def repo_root() -> Path:
    return Path(__file__).resolve().parents[5]


def read_bot_token() -> str:
    env = os.environ.get("LOCALCOMPANION_DISCORD_BOT_TOKEN", "").strip()
    if env:
        return env
    path = repo_root() / TOKEN_FILE
    if not path.is_file():
        return ""
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if text and not text.startswith("#"):
            return text
    return ""
