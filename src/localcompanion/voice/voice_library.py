"""Catálogo local de voces instaladas."""

from __future__ import annotations

import logging
import re
import shutil
from pathlib import Path

import yaml
from pydantic import ValidationError

from localcompanion.voice.models.voice_profile import VoiceProfile

logger = logging.getLogger(__name__)

_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")


class VoiceLibraryError(Exception):
    """La biblioteca rechazó un perfil o una ruta."""


class VoiceLibrary:
    """Escanea `voices/` y valida cada perfil."""

    def __init__(self, voices_dir: Path) -> None:
        self.voices_dir = Path(voices_dir)
        self._voices: dict[str, VoiceProfile] = {}
        self._folders: dict[str, Path] = {}

    def scan(self) -> list[VoiceProfile]:
        self.voices_dir.mkdir(parents=True, exist_ok=True)
        found: dict[str, VoiceProfile] = {}
        folders: dict[str, Path] = {}
        for folder in sorted(self.voices_dir.iterdir()):
            if not folder.is_dir():
                continue
            profile_path = folder / "profile.yaml"
            if not profile_path.is_file():
                logger.debug("Carpeta de voz sin perfil ignorada: %s", folder.name)
                continue
            try:
                profile = self._load_profile(folder, profile_path)
            except VoiceLibraryError as exc:
                logger.warning("Voz rechazada en %s: %s", folder.name, exc)
                continue
            if profile.id in found:
                logger.warning("Id de voz duplicado ignorado: %s", profile.id)
                continue
            found[profile.id] = profile
            folders[profile.id] = folder
        self._voices = found
        self._folders = folders
        logger.info("Biblioteca de voces: %s instaladas", len(found))
        return self.list_voices()

    def list_voices(self) -> list[VoiceProfile]:
        return [self._voices[key] for key in sorted(self._voices)]

    def get(self, voice_id: str) -> VoiceProfile | None:
        return self._voices.get(voice_id)

    def voice_dir(self, voice_id: str) -> Path:
        return self._folders.get(voice_id, self.voices_dir / voice_id)

    def resolve(self, profile: VoiceProfile, relative: str) -> Path:
        folder = self._folders.get(profile.id, self.voices_dir / profile.id).resolve()
        target = (folder / relative).resolve()
        if not target.is_relative_to(folder):
            raise VoiceLibraryError(f"Ruta fuera de la carpeta de la voz: {relative}")
        return target

    def delete(self, voice_id: str) -> None:
        profile = self._voices.get(voice_id)
        if profile is None:
            raise VoiceLibraryError(f"Voz no instalada: {voice_id}")
        folder = self.voice_dir(voice_id)
        shutil.rmtree(folder)
        self._voices.pop(voice_id, None)
        self._folders.pop(voice_id, None)
        logger.info("Voz eliminada: %s", voice_id)

    def _load_profile(self, folder: Path, profile_path: Path) -> VoiceProfile:
        try:
            raw = yaml.safe_load(profile_path.read_text(encoding="utf-8"))
            profile = VoiceProfile.model_validate(raw)
        except (OSError, yaml.YAMLError, ValidationError) as exc:
            raise VoiceLibraryError(f"perfil inválido ({exc})") from exc
        if not _ID.match(profile.id):
            raise VoiceLibraryError(f"id no válido: {profile.id}")
        if profile.engine == "tiny_voca" and not profile.voice_id:
            raise VoiceLibraryError("una voz tiny_voca necesita voice_id (F2 o M2)")
        for relative in (profile.model_path, profile.config_path, profile.preview_path):
            if not relative:
                continue
            path = self._resolve_in(folder, relative)
            if not path.is_file():
                raise VoiceLibraryError(f"archivo ausente: {relative}")
        return profile

    def _resolve_in(self, folder: Path, relative: str) -> Path:
        root = folder.resolve()
        target = (root / relative).resolve()
        if not target.is_relative_to(root):
            raise VoiceLibraryError(f"Ruta fuera de la carpeta de la voz: {relative}")
        return target
