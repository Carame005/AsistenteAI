"""Puente DAVE aislado.

discord.py 2.7.1 mantiene la sesión DAVE, pero no ofrece una API pública para
descifrar el audio recibido. discord-ext-voice-recv 0.5.2a179 solo descifra el
transporte. Este módulo lee la sesión ya creada y descifra cada trama antes de
Opus. No modifica discord.py ni el paquete instalado de voice-recv.

Accesos privados, usados solo aquí:
- VoiceClient._connection.dave_session
- VoiceRecvClient._get_id_from_ssrc
"""

from __future__ import annotations

from typing import Any


class DaveDecryptError(RuntimeError):
    """La trama no pudo descifrarse con la sesión DAVE actual."""


def dave_session(voice_client: Any) -> Any | None:
    """Devuelve la sesión DAVE que discord.py ya asoció a la conexión de voz."""
    connection = getattr(voice_client, "_connection", None)
    return getattr(connection, "dave_session", None)


def user_id_for_ssrc(voice_client: Any, ssrc: int) -> int | None:
    """Asocia un SSRC al ID de Discord anunciado por el gateway de voz."""
    getter = getattr(voice_client, "_get_id_from_ssrc", None)
    if getter is None:
        return None
    user_id = getter(ssrc)
    return int(user_id) if user_id is not None else None


def decrypt_audio(session: Any | None, user_id: int, payload: bytes) -> tuple[bytes, bool]:
    """Descifra una trama de audio.

    Devuelve (opus, passthrough). Si DAVE no está listo, la carga ya es Opus
    de transporte y se marca como passthrough. Si DAVE está listo y falla el
    descifrado, se lanza DaveDecryptError: no se entrega el texto cifrado a Opus.
    """
    if session is None or not bool(getattr(session, "ready", False)):
        return payload, True
    try:
        plain = session.decrypt(user_id, _audio_media_type(), payload)
    except Exception as exc:
        can_passthrough = getattr(session, "can_passthrough", None)
        allowed = bool(can_passthrough()) if callable(can_passthrough) else False
        if allowed:
            return payload, True
        raise DaveDecryptError(str(exc)) from exc
    if not plain:
        raise DaveDecryptError("DAVE devolvió una trama vacía")
    return bytes(plain), False


def _audio_media_type() -> object:
    try:
        from davey import MediaType
    except ImportError:
        return "audio"
    return MediaType.audio
