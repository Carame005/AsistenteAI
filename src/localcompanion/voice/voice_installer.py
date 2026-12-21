"""Instalación controlada de voces Piper."""

from __future__ import annotations

import json
import logging
import re
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

import httpx
import yaml

from localcompanion.voice.models.voice_profile import VoiceProfile
from localcompanion.voice.voice_library import VoiceLibrary, VoiceLibraryError

logger = logging.getLogger(__name__)

VOICES_INDEX_URL = "https://huggingface.co/rhasspy/piper-voices/resolve/main/voices.json"
VOICES_FILE_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
_LICENSE = re.compile(r"(?im)^\s*\*?\s*license:\s*(.+?)\s*$")
_DATASET_URL = re.compile(r"(?im)^\s*\*?\s*url:\s*(\S+)\s*$")


class VoiceInstallError(Exception):
    """La instalación no puede continuar."""


@dataclass(frozen=True)
class LocalVoiceFormat:
    """Formato detectado en el JSON que acompaña a un modelo local."""

    engine: str
    voices: tuple[str, ...] = ()


@dataclass(frozen=True)
class RemoteVoiceInfo:
    key: str
    name: str
    language: str
    size_bytes: int
    license: str
    attribution: str
    model_card: str
    model_path: str
    config_path: str
    source_url: str


class VoiceInstaller:
    """Importa voces locales o las descarga de rhasspy/piper-voices."""

    def __init__(
        self,
        library: VoiceLibrary,
        *,
        max_download_mb: int,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._library = library
        self._max_bytes = max_download_mb * 1024 * 1024
        self._client = client
        self._owns_client = client is None

    async def aclose(self) -> None:
        if self._owns_client and self._client is not None:
            await self._client.aclose()
            self._client = None

    def import_local(
        self,
        model_path: Path,
        config_path: Path,
        *,
        voice_id: str | None = None,
        overwrite: bool = False,
        internal_voice: str | None = None,
    ) -> VoiceProfile:
        model_path = Path(model_path)
        config_path = Path(config_path)
        if model_path.suffix.lower() != ".onnx" or not model_path.is_file():
            raise VoiceInstallError("El modelo debe ser un archivo .onnx existente")
        detected = detect_local_format(config_path)
        if detected.engine == "tiny_voca":
            return self._import_tiny_voca(
                model_path,
                config_path,
                detected,
                voice_id=voice_id,
                overwrite=overwrite,
                internal_voice=internal_voice,
            )
        if not config_path.name.endswith(".onnx.json") or not config_path.is_file():
            raise VoiceInstallError("La configuración debe ser un archivo .onnx.json existente")
        _validate_piper_config(config_path.read_text(encoding="utf-8"))
        chosen = voice_id or model_path.name.removesuffix(".onnx")
        if not _KEY.match(chosen):
            raise VoiceInstallError(f"Id de voz no válido: {chosen}")
        self._ensure_writable(chosen, overwrite)
        folder = self._library.voice_dir(chosen)
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy2(model_path, folder / "model.onnx")
        shutil.copy2(config_path, folder / "model.onnx.json")
        size = (folder / "model.onnx").stat().st_size + (folder / "model.onnx.json").stat().st_size
        profile = VoiceProfile(
            id=chosen,
            name=chosen,
            engine="piper",
            language=_language_from_id(chosen),
            model_id=chosen,
            voice_id=None,
            model_path="model.onnx",
            config_path="model.onnx.json",
            preview_path=None,
            source_url=None,
            license="desconocida",
            attribution="desconocida",
            size_bytes=size,
        )
        _write_profile(folder, profile)
        self._library.scan()
        logger.info("Voz importada: %s", chosen)
        return profile

    def _import_tiny_voca(
        self,
        model_path: Path,
        config_path: Path,
        detected: LocalVoiceFormat,
        *,
        voice_id: str | None,
        overwrite: bool,
        internal_voice: str | None,
    ) -> VoiceProfile:
        speaker = internal_voice or detected.voices[0]
        if speaker not in detected.voices:
            raise VoiceInstallError(f"La voz interna {speaker} no está en el modelo")
        chosen = voice_id or f"{model_path.name.removesuffix('.onnx')}-{speaker.lower()}"
        if not _KEY.match(chosen):
            raise VoiceInstallError(f"Id de voz no válido: {chosen}")
        self._ensure_writable(chosen, overwrite)
        folder = self._library.voice_dir(chosen)
        folder.mkdir(parents=True, exist_ok=True)
        shutil.copy2(model_path, folder / "model.onnx")
        shutil.copy2(config_path, folder / "model.json")
        size = (folder / "model.onnx").stat().st_size + (folder / "model.json").stat().st_size
        profile = VoiceProfile(
            id=chosen,
            name=f"tiny-voca-es {speaker}",
            engine="tiny_voca",
            language="es_ES",
            model_id="tiny-voca-es",
            voice_id=speaker,
            model_path="model.onnx",
            config_path="model.json",
            preview_path=None,
            source_url="https://huggingface.co/marcosmaceo/tiny-voca-es",
            license="Apache-2.0",
            attribution="marcosmaceo/tiny-voca-es (fork de n4ze3m/tiny-voca)",
            size_bytes=size,
        )
        _write_profile(folder, profile)
        self._library.scan()
        logger.info("Voz tiny-voca importada: %s (%s)", chosen, speaker)
        return profile

    async def inspect_remote(self, key: str) -> RemoteVoiceInfo:
        if not _KEY.match(key):
            raise VoiceInstallError(f"Clave de voz no válida: {key}")
        client = self._http()
        index = await _get_json(client, VOICES_INDEX_URL)
        entry = index.get(key) if isinstance(index, dict) else None
        if not isinstance(entry, dict):
            raise VoiceInstallError(f"La voz {key} no está en rhasspy/piper-voices")
        files = entry.get("files")
        if not isinstance(files, dict):
            raise VoiceInstallError("El índice de voces no describe los archivos")
        model_path = _file_ending(files, ".onnx")
        config_path = _file_ending(files, ".onnx.json")
        card_path = _file_ending(files, "MODEL_CARD")
        size = _sizes(files, (model_path, config_path))
        card = await _get_text(client, VOICES_FILE_BASE + card_path)
        language = entry.get("language")
        language_code = key
        if isinstance(language, dict) and isinstance(language.get("code"), str):
            language_code = language["code"]
        name = entry.get("name") if isinstance(entry.get("name"), str) else key
        return RemoteVoiceInfo(
            key=key,
            name=name,
            language=language_code,
            size_bytes=size,
            license=_license_from_card(card),
            attribution=_attribution_from_card(card),
            model_card=card,
            model_path=model_path,
            config_path=config_path,
            source_url=VOICES_FILE_BASE + model_path,
        )

    async def download(
        self,
        key: str,
        *,
        license_accepted: bool,
        overwrite: bool = False,
    ) -> VoiceProfile:
        if not license_accepted:
            raise VoiceInstallError("La licencia no fue aceptada")
        info = await self.inspect_remote(key)
        if info.size_bytes > self._max_bytes:
            raise VoiceInstallError(
                f"La voz ocupa {info.size_bytes} bytes y supera el límite de descarga"
            )
        self._ensure_writable(key, overwrite)
        client = self._http()
        with tempfile.TemporaryDirectory(prefix="lc-voice-") as tmp:
            tmp_dir = Path(tmp)
            model_file = tmp_dir / "model.onnx"
            config_file = tmp_dir / "model.onnx.json"
            await _download(client, VOICES_FILE_BASE + info.model_path, model_file, self._max_bytes)
            await _download(
                client, VOICES_FILE_BASE + info.config_path, config_file, self._max_bytes
            )
            _validate_piper_config(config_file.read_text(encoding="utf-8"))
            folder = self._library.voice_dir(key)
            if folder.exists() and overwrite:
                shutil.rmtree(folder)
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copy2(model_file, folder / "model.onnx")
            shutil.copy2(config_file, folder / "model.onnx.json")
        size = (folder / "model.onnx").stat().st_size + (folder / "model.onnx.json").stat().st_size
        profile = VoiceProfile(
            id=key,
            name=info.name,
            engine="piper",
            language=info.language,
            model_id=key,
            voice_id=None,
            model_path="model.onnx",
            config_path="model.onnx.json",
            preview_path=None,
            source_url=info.source_url,
            license=info.license,
            attribution=info.attribution,
            size_bytes=size,
        )
        _write_profile(folder, profile)
        self._library.scan()
        logger.info("Voz descargada: %s licencia=%s", key, info.license)
        return profile

    def _ensure_writable(self, voice_id: str, overwrite: bool) -> None:
        folder = self._library.voice_dir(voice_id)
        if folder.exists() and not overwrite:
            raise VoiceInstallError(f"La voz {voice_id} ya está instalada")

    def _http(self) -> httpx.AsyncClient:
        if self._client is None:
            self._client = httpx.AsyncClient(timeout=60, follow_redirects=True)
        return self._client


def _write_profile(folder: Path, profile: VoiceProfile) -> None:
    (folder / "profile.yaml").write_text(
        yaml.safe_dump(profile.model_dump(), allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )


def detect_local_format(config_path: Path) -> LocalVoiceFormat:
    """Distingue un JSON de Piper de uno de tiny-voca. No copia nada."""
    config_path = Path(config_path)
    if not config_path.is_file():
        raise VoiceInstallError("La configuración debe ser un archivo JSON existente")
    try:
        loaded = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise VoiceInstallError("El JSON de la voz no es válido") from exc
    if not isinstance(loaded, dict):
        raise VoiceInstallError("El JSON de la voz no tiene un formato conocido")
    if "audio" in loaded:
        return LocalVoiceFormat(engine="piper")
    symbols = loaded.get("symbols")
    voices = loaded.get("voices")
    sample_rate = loaded.get("sample_rate")
    if (
        isinstance(symbols, list)
        and symbols
        and isinstance(voices, list)
        and voices
        and all(isinstance(item, str) and item for item in voices)
        and isinstance(sample_rate, int)
    ):
        return LocalVoiceFormat(engine="tiny_voca", voices=tuple(voices))
    raise VoiceInstallError("El JSON no es de Piper ni de tiny-voca")


def _validate_piper_config(text: str) -> None:
    try:
        loaded = json.loads(text)
    except json.JSONDecodeError as exc:
        raise VoiceInstallError("El JSON de la voz no es válido") from exc
    if not isinstance(loaded, dict) or "audio" not in loaded:
        raise VoiceInstallError("El JSON de la voz no tiene la estructura de Piper")


def _license_from_card(card: str) -> str:
    match = _LICENSE.search(card)
    if match is None:
        return "desconocida"
    value = match.group(1).strip()
    return value or "desconocida"


def _attribution_from_card(card: str) -> str:
    match = _DATASET_URL.search(card)
    if match is None:
        return "desconocida"
    return match.group(1).strip()


def _language_from_id(voice_id: str) -> str:
    head = voice_id.split("-", 1)[0]
    return head or "desconocida"


def _file_ending(files: dict[str, object], suffix: str) -> str:
    matches = [name for name in files if isinstance(name, str) and name.endswith(suffix)]
    if len(matches) != 1:
        raise VoiceInstallError(f"No se encontró un único archivo {suffix}")
    return matches[0]


def _sizes(files: dict[str, object], names: tuple[str, ...]) -> int:
    total = 0
    for name in names:
        meta = files.get(name)
        if not isinstance(meta, dict) or not isinstance(meta.get("size_bytes"), int):
            raise VoiceInstallError(f"Tamaño desconocido para {name}")
        total += meta["size_bytes"]
    return total


async def _get_json(client: httpx.AsyncClient, url: str) -> object:
    response = await client.get(url)
    response.raise_for_status()
    return response.json()


async def _get_text(client: httpx.AsyncClient, url: str) -> str:
    response = await client.get(url)
    response.raise_for_status()
    return response.text


async def _download(client: httpx.AsyncClient, url: str, target: Path, max_bytes: int) -> None:
    written = 0
    async with client.stream("GET", url) as response:
        response.raise_for_status()
        with target.open("wb") as handle:
            async for chunk in response.aiter_bytes():
                written += len(chunk)
                if written > max_bytes:
                    raise VoiceInstallError("La descarga supera el límite de tamaño")
                handle.write(chunk)
    logger.debug("Descargado %s bytes desde %s", written, url)


# La biblioteca valida rutas al escanear; se reexporta el error para la UI.
__all__ = [
    "LocalVoiceFormat",
    "RemoteVoiceInfo",
    "VoiceInstallError",
    "VoiceInstaller",
    "VoiceLibraryError",
    "detect_local_format",
]
