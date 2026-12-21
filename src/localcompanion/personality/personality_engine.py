"""Carga de la personalidad desde YAML."""

from __future__ import annotations

import logging
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

logger = logging.getLogger(__name__)

DEFAULT_PERSONALITY_PATH = Path("config/personality.yaml")


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PersonalityStyle(_Strict):
    archetype: str = "entertainer"
    playful: float = Field(default=0.8, ge=0, le=1)
    curious: float = Field(default=0.8, ge=0, le=1)
    humorous: float = Field(default=0.7, ge=0, le=1)
    expressive: float = Field(default=0.8, ge=0, le=1)


class PersonalityCommunication(_Strict):
    concise_by_default: bool = True
    use_emojis: bool = False
    avoid_repetitive_jokes: bool = True


class Personality(_Strict):
    name: str = "LocalCompanion"
    style: PersonalityStyle = Field(default_factory=PersonalityStyle)
    communication: PersonalityCommunication = Field(default_factory=PersonalityCommunication)


class PersonalityEngine:
    """Define cómo se expresa el personaje. No decide acciones."""

    def __init__(self, personality: Personality | None = None) -> None:
        self.personality = personality or Personality()

    def prompt_fragments(self) -> list[str]:
        style = self.personality.style
        communication = self.personality.communication
        concise = (
            "Sé breve." if communication.concise_by_default else "Puedes extenderte si hace falta."
        )
        emojis = (
            "No uses emojis."
            if not communication.use_emojis
            else "Puedes usar emojis con moderación."
        )
        jokes = (
            "No repitas el mismo chiste."
            if communication.avoid_repetitive_jokes
            else "El humor puede repetirse si encaja."
        )
        fragments = [
            f"Eres {self.personality.name}, un compañero virtual de escritorio.",
            (
                f"Tu estilo es {style.archetype}: juguetón {style.playful}, "
                f"curioso {style.curious}, humor {style.humorous}, expresivo {style.expressive}."
            ),
            "Responde en español, de forma cercana.",
            concise,
            emojis,
            jokes,
            (
                "Empieza cada respuesta con una etiqueta de emoción entre corchetes, "
                "solo una de: [happy], [angry], [embarrassed], [sad]. "
                "Después escribe únicamente el texto que debe leer el usuario."
            ),
            "No incluyas órdenes, JSON ni instrucciones para la aplicación.",
        ]
        logger.debug("Fragmentos de personalidad generados: %s", len(fragments))
        return fragments


def load_personality(path: Path | str = DEFAULT_PERSONALITY_PATH) -> PersonalityEngine:
    personality_path = Path(path)
    if not personality_path.is_file():
        logger.warning(
            "No se encontró %s; se usa la personalidad por defecto",
            personality_path,
        )
        return PersonalityEngine()
    try:
        loaded = yaml.safe_load(personality_path.read_text(encoding="utf-8"))
        if not isinstance(loaded, dict):
            raise ValueError("la personalidad debe ser un mapa")
        personality = Personality.model_validate(loaded)
    except (OSError, yaml.YAMLError, ValidationError, ValueError) as exc:
        logger.error(
            "Personalidad inválida en %s (%s); se usan valores por defecto",
            personality_path,
            exc,
        )
        return PersonalityEngine()
    logger.debug("Personalidad cargada desde %s", personality_path)
    return PersonalityEngine(personality)
