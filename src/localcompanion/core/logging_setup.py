"""Configuración del registro de depuración."""

from __future__ import annotations

import asyncio
import logging
import logging.handlers
import sys
import threading
import warnings
from types import TracebackType
from typing import Any

from localcompanion.core.config import LoggingSettings

_PRIVATE_CONTENT_ENABLED = False
_CONFIGURED = False

_LOG_FORMAT = (
    "%(asctime)s.%(msecs)03d %(levelname)-8s [%(task_name)s] "
    "%(name)s %(module)s:%(lineno)d %(message)s"
)
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


class AsyncTaskFilter(logging.Filter):
    """Añade el nombre de la tarea asyncio actual a cada registro."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            task = asyncio.current_task()
        except RuntimeError:
            task = None
        record.task_name = task.get_name() if task is not None else "-"
        return True


def private(value: object) -> str:
    """Devuelve el contenido solo si el flag de depuración lo permite.

    Cualquier texto del usuario, transcripción, OCR o captura resumida que se
    escriba en el log debe pasar por esta función.
    """
    text = "" if value is None else str(value)
    if _PRIVATE_CONTENT_ENABLED:
        return text
    return f"<redacted len={len(text)}>"


def private_content_enabled() -> bool:
    return _PRIVATE_CONTENT_ENABLED


def _handle_uncaught(
    exc_type: type[BaseException],
    exc: BaseException,
    tb: TracebackType | None,
) -> None:
    if issubclass(exc_type, KeyboardInterrupt):
        sys.__excepthook__(exc_type, exc, tb)
        return
    logging.getLogger("localcompanion.uncaught").critical(
        "Excepción no controlada",
        exc_info=(exc_type, exc, tb),
    )


def _handle_thread_exception(args: threading.ExceptHookArgs) -> None:
    if args.exc_type is not None and issubclass(args.exc_type, SystemExit):
        return
    thread_name = args.thread.name if args.thread is not None else "?"
    logging.getLogger("localcompanion.uncaught").critical(
        "Excepción no controlada en el hilo %s",
        thread_name,
        exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
    )


def install_asyncio_exception_handler(loop: asyncio.AbstractEventLoop) -> None:
    """Registra en el log las excepciones que el bucle asyncio no recoge."""

    def handler(loop: asyncio.AbstractEventLoop, context: dict[str, Any]) -> None:
        exception = context.get("exception")
        message = context.get("message", "Error no controlado en el bucle asyncio")
        log = logging.getLogger("localcompanion.asyncio")
        if isinstance(exception, BaseException):
            log.error("%s", message, exc_info=exception)
        else:
            log.error("%s | contexto=%s", message, context)
        loop.default_exception_handler(context)

    loop.set_exception_handler(handler)


def setup_logging(settings: LoggingSettings) -> None:
    """Activa el registro DEBUG en archivo rotativo y el nivel de consola configurado."""
    global _PRIVATE_CONTENT_ENABLED, _CONFIGURED

    _PRIVATE_CONTENT_ENABLED = settings.log_private_content

    log_path = settings.file_path
    log_path.parent.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT)
    task_filter = AsyncTaskFilter()

    file_handler = logging.handlers.RotatingFileHandler(
        log_path,
        maxBytes=settings.max_bytes,
        backupCount=settings.backup_count,
        encoding="utf-8",
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    file_handler.addFilter(task_filter)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(getattr(logging, settings.console_level.upper(), logging.INFO))
    console_handler.setFormatter(formatter)
    console_handler.addFilter(task_filter)

    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()
    root.setLevel(logging.DEBUG)
    root.addHandler(file_handler)
    root.addHandler(console_handler)
    _setup_discord_log(settings, formatter, task_filter)

    sys.excepthook = _handle_uncaught
    threading.excepthook = _handle_thread_exception
    logging.captureWarnings(True)
    warnings.simplefilter("default")

    _quiet_third_party(settings)
    _set_event_trace(settings.event_trace)

    _CONFIGURED = True
    logging.getLogger(__name__).info(
        "Logging iniciado: archivo=%s consola=%s contenido_privado=%s",
        log_path,
        settings.console_level.upper(),
        settings.log_private_content,
    )
    logging.getLogger(__name__).debug(
        "Formato de log activo; excepciones no controladas redirigidas al log"
    )


_THIRD_PARTY_LOGGERS = ("qasync", "httpcore", "httpcore2", "httpx", "discord")
_DISCORD_LOGGER = "localcompanion.discord"


def _setup_discord_log(
    settings: LoggingSettings,
    formatter: logging.Formatter,
    task_filter: logging.Filter,
) -> None:
    """Deja el detalle de Discord en logs/discord/discord.log."""
    discord_logger = logging.getLogger(_DISCORD_LOGGER)
    for handler in list(discord_logger.handlers):
        discord_logger.removeHandler(handler)
        handler.close()
    discord_path = settings.file_path.parent / "discord" / "discord.log"
    discord_path.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        discord_path,
        maxBytes=settings.max_bytes,
        backupCount=settings.backup_count,
        encoding="utf-8",
    )
    handler.setLevel(logging.DEBUG)
    handler.setFormatter(formatter)
    handler.addFilter(task_filter)
    discord_logger.setLevel(logging.DEBUG)
    discord_logger.addHandler(handler)
    discord_logger.propagate = True
    discord_logger.info("Log de Discord iniciado archivo=%s", discord_path)


def _quiet_third_party(settings: LoggingSettings) -> None:
    level = logging.DEBUG if settings.trace_third_party else logging.WARNING
    for name in _THIRD_PARTY_LOGGERS:
        logging.getLogger(name).setLevel(level)


def _set_event_trace(enabled: bool) -> None:
    logging.getLogger("localcompanion.core.event_bus.trace").setLevel(
        logging.DEBUG if enabled else logging.INFO
    )


def shutdown_logging() -> None:
    """Vacía y cierra los handlers del logger raíz."""
    global _CONFIGURED
    logging.getLogger(__name__).debug("Cerrando handlers de logging")
    logging.shutdown()
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
        handler.close()
    discord_logger = logging.getLogger(_DISCORD_LOGGER)
    for handler in list(discord_logger.handlers):
        discord_logger.removeHandler(handler)
        handler.close()
    _CONFIGURED = False


def logging_configured() -> bool:
    return _CONFIGURED
