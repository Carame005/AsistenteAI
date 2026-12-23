"""Carga y validación de la configuración YAML."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = Path("config/settings.yaml")

_LOG_LEVELS = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}


class _Section(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AppSettings(_Section):
    name: str = "LocalCompanion"
    log_level: str = "INFO"


class LoggingSettings(_Section):
    console_level: str = "INFO"
    file_path: Path = Path("logs/localcompanion.log")
    max_bytes: int = Field(default=5_242_880, gt=0)
    backup_count: int = Field(default=5, ge=0)
    log_private_content: bool = False
    trace_third_party: bool = False
    event_trace: bool = False


class LLMSettings(_Section):
    provider: str = "llamacpp"
    base_url: str = "http://127.0.0.1:8090"
    model: str = "local-model"
    api_key_env: str = "LOCALCOMPANION_LLM_API_KEY"
    timeout_seconds: float = Field(default=120, gt=0)
    connect_timeout_seconds: float = Field(default=10, gt=0)
    max_tokens: int = Field(default=512, gt=0)
    temperature: float = Field(default=0.8, ge=0, le=2)
    health_check_interval_seconds: float = Field(default=15, gt=0)
    startup_wait_seconds: float = Field(default=120, gt=0)
    retry_interval_seconds: float = Field(default=1, gt=0)
    game_cpu_fallback: bool = True


class VoiceSettings(_Section):
    enabled: bool = True
    # Se conserva por compatibilidad. El motor lo elige el perfil de la voz activa.
    tts_engine: str = "piper"
    voices_dir: Path = Path("voices")
    active_voice_id: str | None = None
    speech_rate: float = Field(default=1.0, gt=0)
    volume: float = Field(default=1.0, ge=0, le=1)
    output_device: int | None = None
    max_download_mb: int = Field(default=200, gt=0)


class STTSettings(_Section):
    enabled: bool = False
    model: str = "large-v3-turbo"
    device: str = "cpu"
    compute_type: str = "int8"
    language: str = "es"
    models_dir: Path = Path("models/stt")
    input_device: int | None = None
    listen_mode: str = "push_to_talk"
    silence_seconds: float = Field(default=1.5, gt=0)
    min_speech_seconds: float = Field(default=0.5, gt=0)
    initial_prompt: str = (
        "Conversación coloquial en español de España mientras juega a videojuegos, "
        "con tacos y expresiones."
    )
    max_record_seconds: float = Field(default=30, gt=0)
    review_before_send: bool = True
    interrupt_tts: bool = True
    headphones_mode: bool = False
    barge_in_min_speech_ms: int = Field(default=300, gt=0)
    vram_budget_mb: int = Field(default=10500, gt=0)


class PerceptionSettings(_Section):
    screen_observation_enabled: bool = False
    capture_interval_seconds: float = Field(default=2.0, gt=0)
    capture_interval_max_seconds: float = Field(default=8.0, gt=0)
    analyze_on_significant_change: bool = True
    change_threshold: float = Field(default=0.04, gt=0, le=1)
    save_screenshots: bool = False
    excluded_applications: list[str] = Field(default_factory=list)
    ocr_language: str = "es"
    summary_max_chars: int = Field(default=400, gt=0)
    vision_enabled: bool = True
    vision_max_side: int = Field(default=1024, gt=0)
    vision_max_age_seconds: float = Field(default=30, gt=0)
    force_analysis_seconds: float = Field(default=60, ge=0)
    vision_retry_seconds: float = Field(default=300, gt=0)
    capture_active_window: bool = True
    jit_capture: bool = True
    ocr_max_chars: int = Field(default=1200, gt=0)
    observation_max_tokens: int = Field(default=128, gt=0)
    contexts_dir: Path = Path("config/contexts")


class MemorySettings(_Section):
    enabled: bool = True
    database_path: Path = Path("data/localcompanion.sqlite3")
    recent_message_limit: int = Field(default=20, gt=0)
    context_char_budget: int = Field(default=6000, gt=0)
    context_expiry_days: int = Field(default=14, gt=0)


class BehaviorSettings(_Section):
    autonomous_actions_enabled: bool = False
    global_cooldown_seconds: float = Field(default=60, ge=0)
    max_spontaneous_actions_per_hour: int = Field(default=0, ge=0)
    event_cooldown_seconds: float = Field(default=60, ge=0)
    user_activity_grace_seconds: float = Field(default=20, ge=0)
    min_summary_change: float = Field(default=0.3, ge=0, le=1)
    periodic_comment_seconds: float = Field(default=60, ge=0)
    idle_initiative_seconds: float = Field(default=25, ge=0)
    # Comentarios a ritmo normal antes de empezar a espaciar en modo backoff.
    max_unanswered_initiatives: int = Field(default=2, ge=0)
    unanswered_mode: str = "backoff"
    max_idle_backoff_seconds: float = Field(default=300, gt=0)

    @field_validator("unanswered_mode")
    @classmethod
    def _unanswered_mode(cls, value: str) -> str:
        if value not in {"backoff", "steady"}:
            raise ValueError("unanswered_mode debe ser backoff o steady")
        return value


class AvatarPosition(_Section):
    x: int
    y: int


class DiscordSettings(_Section):
    enabled: bool = True
    incoming_text_limit: int = Field(default=1500, gt=0)
    rate_limit_count: int = Field(default=5, gt=0)
    rate_limit_window_seconds: float = Field(default=60, gt=0)


class AvatarSettings(_Section):
    enabled: bool = True
    expressions_dir: Path = Path("assets/expressions")
    size_px: int = Field(default=400, gt=0)
    always_on_top: bool = True
    position: AvatarPosition | None = None
    emotion_decay_seconds: float = Field(default=30, gt=0)
    talking_hold_ms: int = Field(default=300, ge=0)
    topmost_refresh_seconds: float = Field(default=2.0, gt=0)
    mouth_open_threshold: float = Field(default=0.02, gt=0)
    mouth_close_ms: int = Field(default=80, ge=0)


class Settings(_Section):
    app: AppSettings = Field(default_factory=AppSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)
    llm: LLMSettings = Field(default_factory=LLMSettings)
    voice: VoiceSettings = Field(default_factory=VoiceSettings)
    stt: STTSettings = Field(default_factory=STTSettings)
    perception: PerceptionSettings = Field(default_factory=PerceptionSettings)
    memory: MemorySettings = Field(default_factory=MemorySettings)
    behavior: BehaviorSettings = Field(default_factory=BehaviorSettings)
    avatar: AvatarSettings = Field(default_factory=AvatarSettings)
    discord: DiscordSettings = Field(default_factory=DiscordSettings)


_SECTIONS: dict[str, type[_Section]] = {
    "app": AppSettings,
    "logging": LoggingSettings,
    "llm": LLMSettings,
    "voice": VoiceSettings,
    "stt": STTSettings,
    "perception": PerceptionSettings,
    "memory": MemorySettings,
    "behavior": BehaviorSettings,
    "avatar": AvatarSettings,
    "discord": DiscordSettings,
}


def _format_validation_error(section: str, exc: ValidationError) -> str:
    parts: list[str] = []
    for error in exc.errors():
        location = ".".join(str(item) for item in error["loc"]) or "(raíz)"
        parts.append(f"{section}.{location}: {error['msg']}")
    return "; ".join(parts)


def _validate_log_level(section: str, field: str, value: str) -> str:
    normalized = value.upper()
    if normalized not in _LOG_LEVELS:
        allowed = ", ".join(sorted(_LOG_LEVELS))
        raise ValueError(f"{section}.{field}: nivel de log no válido {value!r}. Valores: {allowed}")
    return normalized


def _build_section(name: str, raw: Any) -> _Section:
    model = _SECTIONS[name]
    if raw is None:
        return model()
    if not isinstance(raw, dict):
        raise ValueError(f"{name}: se esperaba un mapa de claves, se recibió {type(raw).__name__}")
    section = model.model_validate(raw)
    if name == "app":
        assert isinstance(section, AppSettings)
        section = section.model_copy(
            update={"log_level": _validate_log_level("app", "log_level", section.log_level)}
        )
    if name == "logging":
        assert isinstance(section, LoggingSettings)
        section = section.model_copy(
            update={
                "console_level": _validate_log_level(
                    "logging", "console_level", section.console_level
                )
            }
        )
    return section


def _quarantine(path: Path) -> Path:
    backup = path.with_name(path.name + ".bak")
    if backup.exists():
        backup.unlink()
    path.replace(backup)
    return backup


def load_settings(
    path: Path | str = DEFAULT_CONFIG_PATH,
    notices: list[str] | None = None,
) -> Settings:
    """Carga `settings.yaml`.

    Si el archivo falta, el YAML es ilegible o una sección no es válida, registra
    un mensaje claro y usa los valores por defecto de lo afectado. Un archivo
    ilegible se aparta como `.bak`.
    """
    config_path = Path(path)
    if not config_path.is_file():
        logger.warning(
            "No se encontró el archivo de configuración %s; se usan valores por defecto",
            config_path,
        )
        return Settings()

    try:
        raw_text = config_path.read_text(encoding="utf-8")
        loaded = yaml.safe_load(raw_text)
    except (OSError, yaml.YAMLError) as exc:
        backup = _quarantine(config_path)
        message = (
            f"No se pudo leer la configuración; se apartó en {backup.name} "
            "y se usan valores por defecto."
        )
        logger.error("%s (%s)", message, exc)
        if notices is not None:
            notices.append(message)
        return Settings()

    if loaded is None:
        logger.warning(
            "El archivo de configuración %s está vacío; se usan valores por defecto",
            config_path,
        )
        return Settings()
    if not isinstance(loaded, dict):
        backup = _quarantine(config_path)
        message = (
            f"La configuración no es válida; se apartó en {backup.name} "
            "y se usan valores por defecto."
        )
        logger.error("%s", message)
        if notices is not None:
            notices.append(message)
        return Settings()

    unknown = sorted(set(loaded) - set(_SECTIONS))
    for key in unknown:
        logger.warning("Sección de configuración desconocida ignorada: %s", key)

    values: dict[str, _Section] = {}
    for name in _SECTIONS:
        try:
            values[name] = _build_section(name, loaded.get(name))
        except ValidationError as exc:
            logger.error(
                "Configuración inválida en %s; se usan valores por defecto de esa sección. %s",
                config_path,
                _format_validation_error(name, exc),
            )
            values[name] = _SECTIONS[name]()
        except ValueError as exc:
            logger.error(
                "Configuración inválida en %s; se usan valores por defecto de esa sección. %s",
                config_path,
                exc,
            )
            values[name] = _SECTIONS[name]()

    settings = Settings(**values)
    logger.debug("Configuración cargada desde %s", config_path)
    return settings
