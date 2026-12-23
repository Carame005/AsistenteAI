"""Observación periódica de pantalla."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import ApplicationChanged, ScreenChanged
from localcompanion.perception.app_context import ObservationSnapshot, load_app_context
from localcompanion.perception.change_detector import ChangeDetector
from localcompanion.perception.screen_analyzer import ScreenAnalyzer
from localcompanion.perception.screen_capture import ScreenCapture
from localcompanion.perception.window_info import (
    Rect,
    WindowInfo,
    WindowReader,
    executable_name,
    is_excluded,
    own_window_rects,
    usable_rect,
)

logger = logging.getLogger(__name__)

SCREENSHOT_DIR = Path("data/screenshots")


class CurrentWindowReader(WindowReader):
    """Lee la última aplicación externa si el chat de LocalCompanion está delante."""

    def __init__(self, watcher: ScreenWatcher) -> None:
        self._watcher = watcher

    def read(self) -> WindowInfo:
        return self._watcher.current_window()


class ScreenWatcher:
    """Captura solo si la observación está activa y la aplicación no está excluida."""

    def __init__(
        self,
        bus: EventBus,
        capture: ScreenCapture,
        detector: ChangeDetector,
        analyzer: ScreenAnalyzer,
        windows: WindowReader,
        *,
        enabled: bool,
        excluded_applications: list[str],
        analyze_on_significant_change: bool,
        save_screenshots: bool,
        is_paused: Callable[[], bool],
        screenshot_dir: Path = SCREENSHOT_DIR,
        own_rects: Callable[[], list[Rect]] | None = None,
        force_analysis_seconds: float = 0,
        clock: Callable[[], float] | None = None,
        capture_active_window: bool = True,
        contexts_dir: Path | None = None,
        ocr_max_chars: int = 1200,
        jit_capture: bool = True,
        monitor_rect: Callable[[], Rect | None] | None = None,
        capture_interval_seconds: float = 2.0,
        capture_interval_max_seconds: float = 8.0,
    ) -> None:
        self._bus = bus
        self._capture = capture
        self._detector = detector
        self._analyzer = analyzer
        self._windows = windows
        self.enabled = enabled
        self.excluded_applications = list(excluded_applications)
        self.analyze_on_significant_change = analyze_on_significant_change
        self.save_screenshots = save_screenshots
        self._is_paused = is_paused
        self._screenshot_dir = screenshot_dir
        self._last_window: WindowInfo | None = None
        self._last_external: WindowInfo | None = None
        self._own_rects = own_rects or own_window_rects
        self.force_analysis_seconds = force_analysis_seconds
        self._clock = clock or time.monotonic
        self._last_analyzed_at: float | None = None
        self.capture_active_window = capture_active_window
        self.contexts_dir = contexts_dir or Path("config/contexts")
        self.ocr_max_chars = ocr_max_chars
        self.jit_capture = jit_capture
        self._monitor_rect = monitor_rect or _primary_monitor_rect
        self._lock = asyncio.Lock()
        self.captures = 0
        self._base_interval = max(0.1, capture_interval_seconds)
        self._max_interval = max(self._base_interval, capture_interval_max_seconds)
        self._interval = self._base_interval

    def still_allowed(self) -> bool:
        return self.enabled and not self._is_paused()

    def current_window(self) -> WindowInfo:
        window = self._windows.read()
        if window.pid and window.pid == os.getpid() and self._last_external is not None:
            return self._last_external
        return window

    @property
    def current_interval(self) -> float:
        return self._interval

    async def tick(self) -> None:
        async with self._lock:
            await self._tick_locked()

    async def refresh_for_turn(self) -> ObservationSnapshot | None:
        """Captura y OCR frescos para un turno del usuario o de iniciativa."""
        if not self.jit_capture or not self.still_allowed():
            return None
        async with self._lock:
            return await self._refresh_locked()

    async def _tick_locked(self) -> None:
        if not self.still_allowed():
            self._analyzer.clear_frame()
            logger.debug("Observación omitida: apagada o en pausa")
            return
        window = self._windows.read()
        if window.pid and window.pid == os.getpid():
            frame = await self._capture_masked(window, own_foreground=True)
            self._analyzer.store_frame(frame)
            self.captures += 1
            logger.debug("Ventana propia en primer plano; solo se actualiza el frame")
            return
        if is_excluded(window, self.excluded_applications):
            logger.debug("Ventana excluida; no se captura")
            return
        frame = await self._capture_masked(window, own_foreground=False)
        self._analyzer.store_frame(frame)
        self.captures += 1
        self._last_external = window
        if self.save_screenshots:
            _save_bgra(frame, self._screenshot_dir, self.captures)
        significant, score = self._detector.is_significant(frame)
        app_changed = self._last_window is None or window != self._last_window
        self._last_window = window
        if significant:
            await self._bus.publish(ScreenChanged(source="screen_watcher", change_score=score))
        if app_changed:
            await self._bus.publish(
                ApplicationChanged(
                    source="screen_watcher",
                    application=window.executable,
                    title=window.title,
                )
            )
        periodic = self._periodic_due()
        should_analyze = (
            app_changed or (significant and self.analyze_on_significant_change) or periodic
        )
        if app_changed or significant:
            self._interval = self._base_interval
        else:
            self._interval = min(self._max_interval, self._interval * 1.5)
        if not should_analyze:
            logger.debug("Cambio menor; no se analiza score=%.4f", score)
            return
        if app_changed:
            reason = "application"
        elif significant and self.analyze_on_significant_change:
            reason = "screen"
        else:
            reason = "periodic"
        summary = await self._analyzer.analyze(frame, window, reason)
        if summary is not None:
            self._last_analyzed_at = self._clock()

    async def _refresh_locked(self) -> ObservationSnapshot | None:
        if not self.still_allowed():
            self._analyzer.clear_frame()
            return None
        window = self._windows.read()
        own_foreground = bool(window.pid and window.pid == os.getpid())
        context_window = window
        if own_foreground:
            context_window = self._last_external or window
        elif is_excluded(window, self.excluded_applications):
            self._analyzer.clear_frame()
            logger.debug("Captura JIT omitida: ventana excluida")
            return None
        else:
            self._last_external = window
        frame = await self._capture_masked(window, own_foreground=own_foreground)
        self._analyzer.store_frame(frame)
        self.captures += 1
        try:
            text = await self._analyzer.recognize(frame)
        except Exception:
            logger.exception("Fallo del OCR en la captura JIT")
            text = ""
        if not self.still_allowed():
            self._analyzer.clear_frame()
            return None
        summary = self._analyzer.remember(
            frame,
            context_window,
            text,
            ocr_limit=self.ocr_max_chars,
        )
        context = load_app_context(
            context_window,
            self.contexts_dir,
            monitor_rect=self._monitor_rect(),
        )
        snapshot = ObservationSnapshot(
            application=executable_name(context_window) or context.process,
            title=context_window.title,
            executable=context_window.executable,
            pid=context_window.pid,
            ocr_text=self._analyzer.last_ocr,
            summary=summary,
            context=context,
            captured_at=time.monotonic(),
        )
        logger.debug(
            "Captura JIT aplicación=%s kind=%s ocr=%s",
            snapshot.application,
            context.kind,
            len(snapshot.ocr_text),
        )
        return snapshot

    def _grab(self, window: WindowInfo, *, own_foreground: bool) -> np.ndarray:
        region = None
        if self.capture_active_window and not own_foreground:
            region = usable_rect(window.rect)
        return np.array(self._capture.capture(region), copy=True)

    def _capture_masked_sync(self, window: WindowInfo, *, own_foreground: bool) -> np.ndarray:
        frame = self._grab(window, own_foreground=own_foreground)
        rects = self._own_rects()
        mask_regions(frame, rects, getattr(self._capture, "origin", (0, 0)))
        logger.debug("Ventanas propias tapadas=%s", len(rects))
        return frame

    async def _capture_masked(self, window: WindowInfo, *, own_foreground: bool) -> np.ndarray:
        return await asyncio.to_thread(
            self._capture_masked_sync,
            window,
            own_foreground=own_foreground,
        )

    def _periodic_due(self) -> bool:
        if self.force_analysis_seconds <= 0 or self._last_analyzed_at is None:
            return False
        return self._clock() - self._last_analyzed_at >= self.force_analysis_seconds

    def delete_screenshots(self) -> None:
        if not self._screenshot_dir.exists():
            return
        for path in self._screenshot_dir.glob("*"):
            if path.is_file():
                path.unlink()
        logger.info("Capturas de depuración borradas")


def mask_regions(
    frame: np.ndarray,
    rects: list[Rect],
    origin: tuple[int, int],
) -> None:
    """Pinta de negro las ventanas propias, recortadas al frame capturado."""
    height, width = frame.shape[:2]
    origin_x, origin_y = origin
    for left, top, right, bottom in rects:
        x0 = max(0, left - origin_x)
        y0 = max(0, top - origin_y)
        x1 = min(width, right - origin_x)
        y1 = min(height, bottom - origin_y)
        if x0 < x1 and y0 < y1:
            frame[y0:y1, x0:x1] = 0


def _primary_monitor_rect() -> Rect | None:
    try:
        from mss import MSS

        with MSS() as sct:
            monitor = sct.monitors[1]
            left = int(monitor["left"])
            top = int(monitor["top"])
            return (left, top, left + int(monitor["width"]), top + int(monitor["height"]))
    except Exception:
        logger.debug("No se pudo leer el monitor principal", exc_info=True)
        return None


def _save_bgra(frame: np.ndarray, folder: Path, index: int) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    image = np.asarray(frame)
    height, width = image.shape[:2]
    path = folder / f"capture-{index}.bmp"
    path.write_bytes(_bmp_bgra(image, width, height))
    logger.debug("Captura de depuración guardada en %s", path)


def _bmp_bgra(image: np.ndarray, width: int, height: int) -> bytes:
    row = image.reshape(height, width, -1)[:, :, :4]
    pixel_bytes = row[::-1].tobytes()
    header_size = 54
    file_size = header_size + len(pixel_bytes)
    header = bytearray(header_size)
    header[0:2] = b"BM"
    header[2:6] = file_size.to_bytes(4, "little")
    header[10:14] = header_size.to_bytes(4, "little")
    header[14:18] = (40).to_bytes(4, "little")
    header[18:22] = width.to_bytes(4, "little")
    header[22:26] = height.to_bytes(4, "little")
    header[26:28] = (1).to_bytes(2, "little")
    header[28:30] = (32).to_bytes(2, "little")
    return bytes(header) + pixel_bytes
