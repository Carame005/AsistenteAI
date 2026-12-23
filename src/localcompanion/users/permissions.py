"""Permisos mínimos según el rol de la identidad."""

from __future__ import annotations

from localcompanion.users.identity import UserIdentity


def can_use_persistent_memory(user: UserIdentity) -> bool:
    """Un usuario temporal no guarda memoria persistente. El consentimiento se mira aparte."""
    return not user.temporary


def can_link_discord(user: UserIdentity) -> bool:
    return user.role == "owner" and not user.temporary


def can_see_owner_profile(user: UserIdentity) -> bool:
    return user.role == "owner" and not user.temporary
