"""Contadores por hablante. El PCM se mide y se descarta; no se guarda audio."""

from __future__ import annotations

from dataclasses import dataclass, field


def pcm_peak(pcm: bytes) -> int:
    peak = 0
    for offset in range(0, len(pcm) - 1, 2):
        sample = int.from_bytes(pcm[offset : offset + 2], "little", signed=True)
        magnitude = -sample if sample < 0 else sample
        if magnitude > peak:
            peak = magnitude
    return peak


@dataclass
class SpeakerStats:
    user_id: int
    ssrc: int
    frames: int = 0
    pcm_bytes: int = 0
    peak: int = 0
    decrypt_errors: int = 0
    opus_errors: int = 0
    passthrough_frames: int = 0


@dataclass
class ReceiveLedger:
    """Separa el audio recibido por ID de Discord. No usa la voz para identificar."""

    bot_user_id: int | None = None
    speakers: dict[int, SpeakerStats] = field(default_factory=dict)
    ignored_self: int = 0
    unidentified: int = 0
    ignored_non_audio: int = 0
    silence_frames: int = 0

    def speaker(self, user_id: int, ssrc: int) -> SpeakerStats:
        current = self.speakers.get(user_id)
        if current is None:
            current = SpeakerStats(user_id=user_id, ssrc=ssrc)
            self.speakers[user_id] = current
        else:
            current.ssrc = ssrc
        return current

    def note_self(self) -> None:
        self.ignored_self += 1

    def note_unidentified(self) -> None:
        self.unidentified += 1

    def note_non_audio(self) -> None:
        self.ignored_non_audio += 1

    def note_silence(self) -> None:
        self.silence_frames += 1

    def note_decrypt_error(self, user_id: int, ssrc: int) -> None:
        self.speaker(user_id, ssrc).decrypt_errors += 1

    def note_opus_error(self, user_id: int, ssrc: int) -> None:
        self.speaker(user_id, ssrc).opus_errors += 1

    def note_pcm(
        self,
        user_id: int,
        ssrc: int,
        pcm: bytes,
        *,
        passthrough: bool = False,
    ) -> None:
        stats = self.speaker(user_id, ssrc)
        stats.frames += 1
        stats.pcm_bytes += len(pcm)
        stats.peak = max(stats.peak, pcm_peak(pcm))
        if passthrough:
            stats.passthrough_frames += 1

    def is_self(self, user_id: int | None) -> bool:
        return user_id is not None and self.bot_user_id is not None and user_id == self.bot_user_id

    def summary_lines(self) -> list[str]:
        lines = [
            f"hablantes={len(self.speakers)}",
            f"ignorados_propios={self.ignored_self}",
            f"sin_identificar={self.unidentified}",
            f"no_audio={self.ignored_non_audio}",
            f"silencio={self.silence_frames}",
        ]
        for user_id in sorted(self.speakers):
            stats = self.speakers[user_id]
            lines.append(
                f"usuario={stats.user_id} ssrc={stats.ssrc} frames={stats.frames} "
                f"pcm_bytes={stats.pcm_bytes} pico={stats.peak} "
                f"errores_dave={stats.decrypt_errors} errores_opus={stats.opus_errors} "
                f"passthrough={stats.passthrough_frames}"
            )
        return lines
