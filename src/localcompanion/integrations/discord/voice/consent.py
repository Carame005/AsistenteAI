"""Consentimiento previo al procesamiento de audio de un canal de voz."""

from __future__ import annotations

CONSENT_NOTICE = (
    "Esta prueba recibe audio de las personas que hablen en el canal. "
    "No guarda grabaciones. Hay que avisarles y obtener su consentimiento "
    "antes de empezar. Sin --consent no se conecta ni se procesa audio."
)


class ConsentRequired(RuntimeError):
    """El audio de los participantes no se procesa sin consentimiento explícito."""


def require_consent(granted: bool) -> None:
    if not granted:
        raise ConsentRequired(CONSENT_NOTICE)
