"""Observación periódica de pantalla."""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import ApplicationChanged, ScreenChanged
from localcompanion.perception.change_detector import ChangeDetector
from localcompanion.perception.screen_analyzer import ScreenAnalyzer
from localcompanion.perception.screen_capture import ScreenCapture
from localcompanion.perception.window_info import (
    Rect,
    WindowInfo,
    WindowReader,
    is_excluded,
    own_window_rects,
)

logger = logging.getLogger(__name__)

SCREENSHOT_DIR = Path("data/screenshots")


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
        self._own_rects = own_rects or own_window_rects
        self.force_analysis_seconds = force_analysis_seconds
        self._clock = clock or time.monotonic
        self._last_analyzed_at: float | None = None
        self.captures = 0

    def still_allowed(self) -> bool:
        return self.enabled and not self._is_paused()

    async def tick(self) -> None:
        if not self.still_allowed():
            self._analyzer.clear_frame()
            logger.debug("Observación omitida: apagada o en pausa")
            return
        window = self._windows.read()
        if window.pid and window.pid == os.getpid():
            frame = np.array(self._capture.capture(), copy=True)
            mask_regions(frame, self._own_rects(), getattr(self._capture, "origin", (0, 0)))
            self._analyzer.store_frame(frame)
            self.captures += 1
            logger.debug("Ventana propia en primer plano; solo se actualiza el frame")
            return
        if is_excluded(window, self.excluded_applications):
            logger.debug("Ventana excluida; no se captura")
            return
        frame = np.array(self._capture.capture(), copy=True)
        mask_regions(frame, self._own_rects(), getattr(self._capture, "origin", (0, 0)))
        self._analyzer.store_frame(frame)
        self.captures += 1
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
