"""Identificadores internos y cuentas de plataforma."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

from localcompanion.core.paths import writable_root
from localcompanion.core.state_files import quarantine, read_json

logger = logging.getLogger(__name__)

OWNER_ID = "user_carlos"
STORE_PATH = Path("data/users.json")


@dataclass
class UserIdentity:
    internal_id: str
    display_name: str
    role: str
    platform_accounts: dict[str, str] = field(default_factory=dict)
    temporary: bool = False


class IdentityStore:
    """Resuelve una cuenta de plataforma a una identidad interna."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (writable_root() / STORE_PATH)
        self._users: dict[str, UserIdentity] = {}
        self._temporary: dict[tuple[str, str], UserIdentity] = {}
        self._load()
        self._ensure_owner()

    def owner(self) -> UserIdentity:
        return self._users[OWNER_ID]

    def resolve(self, platform: str, platform_user_id: str) -> UserIdentity:
        """Devuelve la identidad conocida o crea una temporal sin guardarla."""
        platform = platform.strip() or "desktop"
        platform_user_id = platform_user_id.strip()
        if platform == "desktop" and platform_user_id in {"", "local", OWNER_ID}:
            return self.owner()
        for user in self._users.values():
            if user.platform_accounts.get(platform) == platform_user_id:
                return user
        key = (platform, platform_user_id or "desconocido")
        existing = self._temporary.get(key)
        if existing is not None:
            return existing
        temporary = UserIdentity(
            internal_id=f"temp_{platform}_{key[1]}",
            display_name="Invitado",
            role="guest",
            platform_accounts={platform: key[1]},
            temporary=True,
        )
        self._temporary[key] = temporary
        logger.info("Identidad temporal platform=%s", platform)
        return temporary

    def remember_discord_name(self, discord_user_id: str, display_name: str) -> UserIdentity:
        user = self.resolve("discord", discord_user_id)
        name = display_name.strip()
        if name:
            user.display_name = name
        return user

    def accept_discord_memory(self, discord_user_id: str, display_name: str) -> UserIdentity:
        """Pasa a identidad estable cuando esa cuenta de Discord acepta la memoria."""
        user_id = discord_user_id.strip()
        if not user_id.isdigit():
            raise ValueError("El Discord ID del mensaje no es válido")
        current = self.resolve("discord", user_id)
        if current.role == "owner" and not current.temporary:
            return current
        name = display_name.strip() or current.display_name or "Invitado"
        saved = UserIdentity(
            internal_id=f"user_discord_{user_id}",
            display_name=name,
            role="guest",
            platform_accounts={"discord": user_id},
        )
        self._users[saved.internal_id] = saved
        self._temporary.pop(("discord", user_id), None)
        self._save()
        logger.info("Identidad de Discord guardada tras consentimiento")
        return saved

    def link_discord(self, discord_user_id: str, *, verified: bool) -> UserIdentity:
        """Asocia un Discord ID solo si OAuth2 verificó la cuenta."""
        if not verified:
            raise ValueError("El Discord ID tiene que venir de una cuenta verificada")
        user_id = discord_user_id.strip()
        if not user_id.isdigit():
            raise ValueError("El Discord ID verificado no es válido")
        owner = self.owner()
        owner.platform_accounts["discord"] = user_id
        self._temporary.pop(("discord", user_id), None)
        self._save()
        logger.info("Cuenta de Discord vinculada al propietario")
        return owner

    def _ensure_owner(self) -> None:
        owner = self._users.get(OWNER_ID)
        if owner is None:
            owner = UserIdentity(
                internal_id=OWNER_ID,
                display_name="Carlos",
                role="owner",
                platform_accounts={"desktop": "local"},
            )
            self._users[OWNER_ID] = owner
            self._save()
            return
        owner.role = "owner"
        owner.platform_accounts.setdefault("desktop", "local")

    def _load(self) -> None:
        raw = read_json(self.path)
        if raw is None:
            return
        try:
            if not isinstance(raw, dict):
                raise ValueError("la identidad debe ser un objeto")
            users = raw.get("users", [])
            if not isinstance(users, list):
                raise ValueError("users debe ser una lista")
            for item in users:
                if not isinstance(item, dict):
                    continue
                internal_id = str(item.get("internal_id", "")).strip()
                if not internal_id:
                    continue
                accounts = item.get("platform_accounts", {})
                if not isinstance(accounts, dict):
                    accounts = {}
                self._users[internal_id] = UserIdentity(
                    internal_id=internal_id,
                    display_name=str(item.get("display_name", internal_id)),
                    role=str(item.get("role", "guest")),
                    platform_accounts={str(key): str(value) for key, value in accounts.items()},
                )
        except (TypeError, ValueError, AttributeError):
            quarantine(self.path)
            self._users = {}
            logger.warning("La identidad guardada no era válida y se apartó")

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "users": [
                {
                    "internal_id": user.internal_id,
                    "display_name": user.display_name,
                    "role": user.role,
                    "platform_accounts": user.platform_accounts,
                }
                for user in self._users.values()
                if not user.temporary
            ]
        }
        self.path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
