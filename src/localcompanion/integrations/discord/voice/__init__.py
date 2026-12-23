"""Prueba aislada de recepción de voz. No forma parte del arranque de Airi."""

from localcompanion.integrations.discord.voice.consent import ConsentRequired, require_consent
from localcompanion.integrations.discord.voice.ledger import ReceiveLedger, SpeakerStats

__all__ = [
    "ConsentRequired",
    "ReceiveLedger",
    "SpeakerStats",
    "require_consent",
]
