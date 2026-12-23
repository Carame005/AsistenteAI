"""Resumen compacto de la pantalla. No llama al LLM."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable

import numpy as np

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import ScreenAnalysisCompleted, ScreenAnalysisRequested
from localcompanion.core.logging_setup import private
from localcompanion.core.state_manager import AppState, StateManager
from localcompanion.perception.ocr.base import OcrEngine
from localcompanion.perception.window_info import WindowInfo, executable_name

logger = logging.getLogger(__name__)


class ScreenAnalyzer:
    """Hace OCR y publica un resumen breve. Guarda el último frame tapado para la visión."""

    def __init__(
        self,
        bus: EventBus,
        state: StateManager,
        ocr: OcrEngine,
        *,
        summary_max_chars: int,
        still_allowed: Callable[[], bool],
    ) -> None:
        self._bus = bus
        self._state = state
        self._ocr = ocr
        self._summary_max_chars = summary_max_chars
        self._still_allowed = still_allowed
        self.last_summary = ""
        self.last_ocr = ""
        self.last_window: WindowInfo | None = None
        self.last_frame: np.ndarray | None = None
        self.last_frame_at: float | None = None
        self.multimodal_enabled = False

    def store_frame(self, image: np.ndarray) -> None:
        """Guarda el frame tapado para la visión, sin OCR."""
        if not self._still_allowed():
            self.clear_frame()
            return
        self.last_frame = np.array(image, copy=True)
        self.last_frame_at = time.monotonic()

    async def analyze(self, image: np.ndarray, window: WindowInfo, reason: str) -> str | None:
        if not self._still_allowed():
            self.clear_frame()
            logger.debug("Análisis de pantalla omitido: observación detenida")
            return None
        self.store_frame(image)
        entered = False
        if self._state.state is AppState.IDLE:
            await self._state.set_state(AppState.OBSERVING, reason="screen_analysis")
            entered = True
        await self._bus.publish(ScreenAnalysisRequested(source="screen_analyzer", reason=reason))
        started = time.perf_counter()
        try:
            text = await self._ocr.recognize(image)
        except Exception:
            logger.exception("Fallo del OCR")
            text = ""
        logger.info(
            "Percepción análisis latencia_ms=%.1f motivo=%s",
            (time.perf_counter() - started) * 1000,
            reason,
        )
        if not self._still_allowed():
            self.clear_frame()
            logger.debug("Resumen de pantalla descartado: la observación se detuvo")
            await self._leave(entered)
            return None
        summary = _compact(window, text, self._summary_max_chars)
        self.last_summary = summary
        self.last_ocr = " ".join(text.split())
        self.last_window = window
        logger.debug("Resumen de pantalla texto=%s", private(summary))
        await self._bus.publish(
            ScreenAnalysisCompleted(
                source="screen_analyzer",
                summary=summary,
                application=window.executable,
                title=window.title,
            )
        )
        await self._leave(entered)
        return summary

    async def recognize(self, image: np.ndarray) -> str:
        return await self._ocr.recognize(image)

    def remember(
        self,
        image: np.ndarray,
        window: WindowInfo,
        text: str,
        *,
        ocr_limit: int,
    ) -> str:
        """Actualiza frame, OCR y resumen sin publicar eventos de análisis."""
        self.store_frame(image)
        excerpt = " ".join(text.split())
        if len(excerpt) > ocr_limit:
            excerpt = excerpt[: ocr_limit - 1].rstrip() + "…"
        self.last_ocr = excerpt
        self.last_window = window
        self.last_summary = _compact(window, text, self._summary_max_chars)
        return self.last_summary

    def clear_frame(self) -> None:
        self.last_frame = None
        self.last_frame_at = None

    async def _leave(self, entered: bool) -> None:
        if entered and self._state.state is AppState.OBSERVING:
            await self._state.set_state(AppState.IDLE, reason="screen_analysis_done")


def _compact(window: WindowInfo, text: str, limit: int) -> str:
    excerpt = " ".join(text.split())
    if len(excerpt) > limit:
        excerpt = excerpt[: limit - 1].rstrip() + "…"
    parts = []
    name = executable_name(window)
    if name:
        parts.append(f"Aplicación activa: {name}")
    if window.title:
        parts.append(f"Título: {window.title}")
    if excerpt:
        parts.append(f"Texto: {excerpt}")
    return " | ".join(parts) if parts else "Sin texto visible"
