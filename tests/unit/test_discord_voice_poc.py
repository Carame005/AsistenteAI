"""Pruebas de la recepción de voz sin conectar Discord ni guardar audio."""

from __future__ import annotations

from pathlib import Path

import pytest

from localcompanion.integrations.discord.voice.consent import ConsentRequired, require_consent
from localcompanion.integrations.discord.voice.dave_bridge import (
    DaveDecryptError,
    decrypt_audio,
    user_id_for_ssrc,
)
from localcompanion.integrations.discord.voice.ledger import ReceiveLedger, pcm_peak
from localcompanion.integrations.discord.voice.secrets import read_bot_token


class _Session:
    def __init__(self, *, ready: bool, plain: bytes | None = None, fail: bool = False) -> None:
        self.ready = ready
        self.plain = plain
        self.fail = fail

    def decrypt(self, user_id: int, media_type: object, payload: bytes) -> bytes:
        if self.fail:
            raise ValueError("Failed to decrypt: NoDecryptorForUser")
        assert user_id == 42
        assert payload == b"cipher"
        return self.plain or b""

    def can_passthrough(self) -> bool:
        return False


class _Voice:
    def __init__(self) -> None:
        self._map = {7: 42}

    def _get_id_from_ssrc(self, ssrc: int) -> int | None:
        return self._map.get(ssrc)


def test_consent_is_required_before_audio() -> None:
    with pytest.raises(ConsentRequired):
        require_consent(False)
    require_consent(True)


def test_speakers_stay_separated_and_pcm_is_not_kept() -> None:
    ledger = ReceiveLedger(bot_user_id=1)
    ledger.note_pcm(10, 100, b"\x10\x00\x20\x00")
    ledger.note_pcm(11, 200, b"\x01\x00")
    ledger.note_pcm(10, 100, b"\x30\x00")

    assert set(ledger.speakers) == {10, 11}
    assert ledger.speakers[10].frames == 2
    assert ledger.speakers[10].ssrc == 100
    assert ledger.speakers[11].frames == 1
    assert ledger.speakers[10].pcm_bytes == 6
    assert not hasattr(ledger.speakers[10], "pcm")
    assert "10" in "\n".join(ledger.summary_lines())


def test_own_audio_and_unknown_ssrc_are_not_treated_as_input() -> None:
    ledger = ReceiveLedger(bot_user_id=99)
    assert ledger.is_self(99)
    assert not ledger.is_self(10)
    ledger.note_self()
    ledger.note_unidentified()
    assert ledger.ignored_self == 1
    assert ledger.unidentified == 1
    assert ledger.speakers == {}


def test_ssrc_maps_to_discord_id() -> None:
    assert user_id_for_ssrc(_Voice(), 7) == 42
    assert user_id_for_ssrc(_Voice(), 8) is None


def test_dave_decrypt_errors_do_not_return_ciphertext() -> None:
    plain, passthrough = decrypt_audio(_Session(ready=False), 42, b"opus")
    assert plain == b"opus"
    assert passthrough is True

    plain, passthrough = decrypt_audio(_Session(ready=True, plain=b"opus"), 42, b"cipher")
    assert plain == b"opus"
    assert passthrough is False

    with pytest.raises(DaveDecryptError):
        decrypt_audio(_Session(ready=True, fail=True), 42, b"cipher")


def test_decrypt_error_is_counted_per_speaker() -> None:
    ledger = ReceiveLedger()
    ledger.note_decrypt_error(10, 100)
    ledger.note_opus_error(10, 100)
    assert ledger.speakers[10].decrypt_errors == 1
    assert ledger.speakers[10].opus_errors == 1
    assert ledger.speakers[10].frames == 0


def test_pcm_peak_reads_signed_samples() -> None:
    assert pcm_peak(b"\x00\x80\xff\x7f") == 32768


def test_desktop_app_does_not_import_voice_probe() -> None:
    source = Path("src/localcompanion/core/application.py").read_text(encoding="utf-8")
    assert "integrations.discord.voice" not in source
    assert "integrations.discord_text" in source


def test_token_reader_ignores_comments(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    token_file = tmp_path / "token.txt"
    token_file.write_text("# comentario\nsecreto-de-prueba\n", encoding="utf-8")
    monkeypatch.delenv("LOCALCOMPANION_DISCORD_BOT_TOKEN", raising=False)
    monkeypatch.setattr(
        "localcompanion.integrations.discord.voice.secrets.repo_root",
        lambda: tmp_path,
    )
    monkeypatch.setattr(
        "localcompanion.integrations.discord.voice.secrets.TOKEN_FILE",
        Path("token.txt"),
    )
    assert read_bot_token() == "secreto-de-prueba"
