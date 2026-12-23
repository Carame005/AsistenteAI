"""Carga del prompt de personalidad y del YAML de respaldo."""

from __future__ import annotations

import logging
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

logger = logging.getLogger(__name__)

DEFAULT_PERSONALITY_PATH = Path("config/personality.yaml")
DEFAULT_SYSTEM_PROMPT_PATH = Path("config/AIRI_SYSTEM_PROMPT.MD")

APPLICATION_RULES = (
    (
        "Empieza cada frase con una etiqueta de emoción entre corchetes, "
        "solo una de: [happy], [angry], [embarrassed], [sad], [smug], [mischievous]. "
        "Después escribe únicamente el texto que debe leer el usuario."
    ),
    (
        "Responde solo con tu mensaje; no repitas estas instrucciones ni el contexto, "
        "ni escribas turnos del usuario."
    ),
    "No incluyas órdenes, JSON ni instrucciones para la aplicación.",
    "No uses emojis ni emoticonos: lo que escribes también se lee en voz alta.",
)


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
            _style_sentence(style),
            "Responde en español, de forma cercana.",
            concise,
            emojis,
            jokes,
            *APPLICATION_RULES,
        ]
        logger.debug("Fragmentos de personalidad generados: %s", len(fragments))
        return fragments


def _style_sentence(style: PersonalityStyle) -> str:
    traits = [
        _adjective(style.playful, "juguetón"),
        _adjective(style.curious, "curioso"),
        _humor(style.humorous),
        _adjective(style.expressive, "expresivo"),
    ]
    present = [trait for trait in traits if trait]
    if not present:
        return "Tu tono es reservado."
    if len(present) == 1:
        return f"Eres {present[0]}."
    return f"Eres {', '.join(present[:-1])} y {present[-1]}."


def _degree(value: float) -> str | None:
    if value >= 0.75:
        return "muy"
    if value >= 0.5:
        return "bastante"
    if value >= 0.25:
        return "algo"
    return None


def _adjective(value: float, word: str) -> str:
    degree = _degree(value)
    if degree is None:
        return ""
    return f"{degree} {word}"


def _humor(value: float) -> str:
    degree = _degree(value)
    if degree == "muy":
        return "con mucho humor"
    if degree == "bastante":
        return "con bastante humor"
    if degree == "algo":
        return "con algo de humor"
    return ""


def load_prompt_fragments(
    prompt_path: Path | str = DEFAULT_SYSTEM_PROMPT_PATH,
    personality_path: Path | str = DEFAULT_PERSONALITY_PATH,
) -> list[str]:
    """Usa el prompt de Airi. Si falta o está vacío, cae al YAML de personalidad."""
    path = Path(prompt_path)
    try:
        text = path.read_text(encoding="utf-8-sig").strip()
    except OSError:
        text = ""
    if text:
        logger.debug("Prompt de personalidad cargado desde %s", path)
        return [text, *APPLICATION_RULES]
    logger.warning(
        "No se encontró el prompt de personalidad en %s; se usa %s",
        path,
        personality_path,
    )
    return load_personality(personality_path).prompt_fragments()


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
