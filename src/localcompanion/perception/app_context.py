"""Contexto de la aplicación activa: tipo, ficha y instrucciones de atención."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

from localcompanion.perception.window_info import Rect, WindowInfo, executable_name, process_stem

logger = logging.getLogger(__name__)

CHAT_PROCESSES = frozenset(
    {
        "discord",
        "slack",
        "telegram",
        "teams",
        "ms-teams",
        "whatsapp",
        "signal",
        "element",
        "messenger",
    }
)
# Navegadores, escritorio y herramientas de escritorio no son juegos aunque ocupen la pantalla.
NOT_GAME_PROCESSES = frozenset(
    {
        "explorer",
        "opera",
        "opera_gx",
        "chrome",
        "msedge",
        "firefox",
        "brave",
        "vivaldi",
        "chromium",
        "windowsterminal",
        "cmd",
        "powershell",
        "pwsh",
        "code",
        "cursor",
        "devenv",
        "notepad",
        "notepad++",
        "spotify",
        "vlc",
        "wmplayer",
        "applicationframehost",
        "systemsettings",
        "searchhost",
        "shellexperiencehost",
        "textinputhost",
    }
)
_KIND_LINE = re.compile(r"^kind:\s*(game|chat|other)\s*$", re.IGNORECASE)
_SAFE_STEM = re.compile(r"^[a-z0-9._-]+$")
_MAX_CONTEXT_CHARS = 6000
_FULLSCREEN_RATIO = 0.85

GAME_ATTENTION = (
    "Ignora menús estáticos o bordes del HUD; céntrate en la acción principal, "
    "eventos recientes y el texto OCR extraído de diálogos o estado."
)
CHAT_ATTENTION = (
    "Céntrate únicamente en los últimos mensajes del canal o conversación activa, "
    "ignorando listas de servidores o barras laterales."
)
OTHER_ATTENTION = (
    "Céntrate en el contenido principal de la ventana activa y en el texto OCR; "
    "ignora barras, menús fijos y adornos de la interfaz."
)


@dataclass(frozen=True)
class AppContext:
    """Ficha opcional y tipo de la aplicación en primer plano."""

    process: str
    kind: str
    sheet: str
    attention: str


@dataclass(frozen=True)
class ObservationSnapshot:
    """Captura, OCR y contexto tomados en el momento del turno."""

    application: str
    title: str
    executable: str
    pid: int
    ocr_text: str
    summary: str
    context: AppContext
    captured_at: float

    @property
    def attention(self) -> str:
        return self.context.attention

    def prompt_text(self) -> str:
        return observation_prompt(self)

    def window_key(self) -> tuple[int, str]:
        return (self.pid, process_stem(self.executable) or self.application.lower())


def attention_for(kind: str) -> str:
    if kind == "game":
        return GAME_ATTENTION
    if kind == "chat":
        return CHAT_ATTENTION
    return OTHER_ATTENTION


def classify_kind(
    window: WindowInfo,
    *,
    sheet_kind: str | None = None,
    monitor_rect: Rect | None = None,
) -> str:
    if sheet_kind in {"game", "chat", "other"}:
        return sheet_kind
    stem = process_stem(window.executable)
    if stem in CHAT_PROCESSES:
        return "chat"
    if stem in NOT_GAME_PROCESSES:
        return "other"
    if _looks_fullscreen(window.rect, monitor_rect):
        return "game"
    return "other"


def load_app_context(
    window: WindowInfo,
    contexts_dir: Path,
    *,
    monitor_rect: Rect | None = None,
) -> AppContext:
    process = executable_name(window) or "desconocida"
    sheet, sheet_kind = _read_sheet(contexts_dir, window.executable)
    kind = classify_kind(window, sheet_kind=sheet_kind, monitor_rect=monitor_rect)
    return AppContext(
        process=process,
        kind=kind,
        sheet=sheet,
        attention=attention_for(kind),
    )


def window_changed_drastically(previous: WindowInfo, current: WindowInfo) -> bool:
    """Un cambio de proceso o de PID invalida un comentario de iniciativa."""
    if previous.pid and current.pid and previous.pid != current.pid:
        return True
    left = process_stem(previous.executable)
    right = process_stem(current.executable)
    if left and right and left != right:
        return True
    return False


def observation_prompt(snapshot: ObservationSnapshot) -> str:
    """Texto estructurado que acompaña a la imagen en el turno."""
    lines = [
        f"Aplicación activa: {snapshot.application} | Título: {snapshot.title or '(sin título)'}",
        snapshot.context.attention,
    ]
    if snapshot.ocr_text:
        lines.append("Texto OCR de la ventana activa:")
        lines.append(snapshot.ocr_text)
    if snapshot.context.sheet:
        lines.append("Contexto de la aplicación:")
        lines.append(snapshot.context.sheet)
    return "\n".join(lines)


def _looks_fullscreen(window_rect: Rect | None, monitor_rect: Rect | None) -> bool:
    if window_rect is None or monitor_rect is None:
        return False
    win_w = window_rect[2] - window_rect[0]
    win_h = window_rect[3] - window_rect[1]
    mon_w = monitor_rect[2] - monitor_rect[0]
    mon_h = monitor_rect[3] - monitor_rect[1]
    if win_w <= 0 or win_h <= 0 or mon_w <= 0 or mon_h <= 0:
        return False
    return (win_w * win_h) >= (_FULLSCREEN_RATIO * mon_w * mon_h)


def _read_sheet(contexts_dir: Path, executable: str) -> tuple[str, str | None]:
    stem = process_stem(executable)
    if not stem or not _SAFE_STEM.fullmatch(stem):
        return "", None
    try:
        root = contexts_dir.resolve()
    except OSError:
        return "", None
    path = (root / f"{stem}.md").resolve()
    if path.parent != root or not path.is_file():
        return "", None
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        logger.debug("No se pudo leer la ficha de contexto %s", path, exc_info=True)
        return "", None
    kind: str | None = None
    body_lines: list[str] = []
    for index, line in enumerate(raw.splitlines()):
        if index == 0:
            match = _KIND_LINE.match(line.strip())
            if match:
                kind = match.group(1).lower()
                continue
        body_lines.append(line)
    sheet = "\n".join(body_lines).strip()
    if len(sheet) > _MAX_CONTEXT_CHARS:
        sheet = sheet[: _MAX_CONTEXT_CHARS - 1].rstrip() + "…"
    logger.debug("Ficha de contexto proceso=%s kind=%s caracteres=%s", stem, kind, len(sheet))
    return sheet, kind
