"""Sink de recepción: identifica al hablante, descifra DAVE y descarta el PCM."""

from __future__ import annotations

import logging
from typing import Any

from discord.ext import voice_recv
from discord.opus import Decoder

from localcompanion.integrations.discord.voice.dave_bridge import (
    DaveDecryptError,
    dave_session,
    decrypt_audio,
    user_id_for_ssrc,
)
from localcompanion.integrations.discord.voice.ledger import ReceiveLedger

logger = logging.getLogger("localcompanion.discord.voice")

OPUS_PAYLOAD = 120


class ProbeSink(voice_recv.AudioSink):
    """Recibe Opus ya descifrado en transporte y separa el resultado por usuario."""

    def __init__(self, ledger: ReceiveLedger) -> None:
        super().__init__()
        self.ledger = ledger
        self._decoders: dict[int, Decoder] = {}

    def wants_opus(self) -> bool:
        return True

    def write(self, user: Any, data: Any) -> None:
        try:
            self._write(user, data)
        except Exception:
            logger.exception("Fallo al procesar una trama de voz; la recepción sigue")

    def cleanup(self) -> None:
        self._decoders.clear()

    def _write(self, user: Any, data: Any) -> None:
        packet = getattr(data, "packet", None)
        ssrc = int(getattr(packet, "ssrc", 0) or 0)
        payload_type = getattr(packet, "payload", OPUS_PAYLOAD)
        if payload_type not in (None, OPUS_PAYLOAD) and not _is_generated(packet):
            self.ledger.note_non_audio()
            return
        silence = getattr(packet, "is_silence", None)
        if packet is not None and callable(silence) and silence():
            self.ledger.note_silence()
            return

        user_id = _user_id(user)
        if user_id is None and self.voice_client is not None:
            user_id = user_id_for_ssrc(self.voice_client, ssrc)
        if self.ledger.is_self(user_id):
            self.ledger.note_self()
            return
        if user_id is None:
            self.ledger.note_unidentified()
            return

        opus = getattr(data, "opus", None) or b""
        if not opus:
            self.ledger.note_silence()
            return

        session = dave_session(self.voice_client) if self.voice_client is not None else None
        try:
            plain, passthrough = decrypt_audio(session, user_id, bytes(opus))
        except DaveDecryptError:
            self.ledger.note_decrypt_error(user_id, ssrc)
            return

        decoder = self._decoders.get(user_id)
        if decoder is None:
            decoder = Decoder()
            self._decoders[user_id] = decoder
        try:
            pcm = decoder.decode(plain, fec=False)
        except Exception:
            self.ledger.note_opus_error(user_id, ssrc)
            return
        self.ledger.note_pcm(user_id, ssrc, pcm, passthrough=passthrough)
        del pcm


def _user_id(user: Any) -> int | None:
    if user is None:
        return None
    raw = getattr(user, "id", None)
    return int(raw) if raw is not None else None


def _is_generated(packet: Any) -> bool:
    return packet is not None and not hasattr(packet, "payload")
