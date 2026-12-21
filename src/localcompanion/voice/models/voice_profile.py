"""Perfil de una voz instalada."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class VoiceProfile(BaseModel):
    """Metadatos de una voz. Las rutas son relativas a la carpeta de la voz."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    engine: str = Field(min_length=1)
    language: str = Field(min_length=1)
    model_id: str
    voice_id: str | None = None
    model_path: str = Field(min_length=1)
    config_path: str = Field(min_length=1)
    preview_path: str | None = None
    source_url: str | None = None
    license: str = "desconocida"
    attribution: str = "desconocida"
    size_bytes: int = Field(default=0, ge=0)
