"""Identidad interna, permisos y cuentas de plataforma."""

from localcompanion.users.identity import IdentityStore, UserIdentity
from localcompanion.users.permissions import can_link_discord, can_use_persistent_memory

__all__ = [
    "IdentityStore",
    "UserIdentity",
    "can_link_discord",
    "can_use_persistent_memory",
]
