"""Elección guardada entre los GGUF Q4_0, Q6_K y Q8_0."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

CHOICE_PATH = Path("data/model_choice.json")
DEFAULT_QUANT = "q4"


@dataclass(frozen=True)
class ModelOption:
    quant: str
    label: str
    relative_path: Path


MODEL_OPTIONS: tuple[ModelOption, ...] = (
    ModelOption("q4", "Q4_0", Path("models/llm/gemma-4-E4B_q4_0-it.gguf")),
    ModelOption("q6", "Q6_K", Path("models/llm/google_gemma-4-E4B-it-Q6_K.gguf")),
    ModelOption("q8", "Q8_0", Path("models/llm/gemma-4-E4B-it-Q8_0.gguf")),
)

KNOWN_MODEL_FILES = tuple(option.relative_path.name for option in MODEL_OPTIONS)


def option_for(quant: str) -> ModelOption | None:
    for option in MODEL_OPTIONS:
        if option.quant == quant:
            return option
    return None


def model_path(root: Path, quant: str) -> Path | None:
    option = option_for(quant)
    if option is None:
        return None
    return root / option.relative_path


def installed_quants(root: Path) -> tuple[str, ...]:
    return tuple(
        option.quant for option in MODEL_OPTIONS if (root / option.relative_path).is_file()
    )


def load_choice(path: Path = CHOICE_PATH) -> str | None:
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        logger.warning("No se pudo leer la elección de modelo")
        return None
    quant = raw.get("quant") if isinstance(raw, dict) else None
    if not isinstance(quant, str) or option_for(quant) is None:
        logger.warning("Elección de modelo no válida")
        return None
    return quant


def save_choice(quant: str, path: Path = CHOICE_PATH) -> None:
    if option_for(quant) is None:
        raise ValueError(f"Cuantización no válida: {quant}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"quant": quant}, indent=2), encoding="utf-8")
    logger.info("Elección de modelo guardada quant=%s", quant)


def preferred_quant(root: Path, path: Path = CHOICE_PATH) -> str | None:
    installed = installed_quants(root)
    if not installed:
        return None
    saved = load_choice(path)
    if saved in installed:
        return saved
    if DEFAULT_QUANT in installed:
        return DEFAULT_QUANT
    return installed[0]
