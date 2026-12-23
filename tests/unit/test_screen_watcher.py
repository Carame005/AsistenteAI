"""Pruebas de la observación de pantalla con dobles."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

import numpy as np

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import (
    ApplicationChanged,
    BaseEvent,
    EventType,
    ScreenAnalysisCompleted,
    ScreenAnalysisRequested,
)
from localcompanion.core.state_manager import AppState, StateManager
from localcompanion.perception.change_detector import ChangeDetector
from localcompanion.perception.ocr.base import OcrEngine
from localcompanion.perception.screen_analyzer import ScreenAnalyzer
from localcompanion.perception.screen_capture import ScreenCapture
from localcompanion.perception.screen_watcher import ScreenWatcher, mask_regions
from localcompanion.perception.window_info import WindowInfo, WindowReader


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeCapture(ScreenCapture):
    def __init__(self, frames: list[np.ndarray]) -> None:
        self.frames = frames
        self.calls = 0
        self.origin = (0, 0)
        self.last_region = None

    def capture(self, region=None) -> np.ndarray:
        self.last_region = region
        frame = self.frames[min(self.calls, len(self.frames) - 1)]
        self.calls += 1
        return frame


class FakeOcr(OcrEngine):
    def __init__(self, text: str = "hola pantalla", delay: float = 0) -> None:
        self.text = text
        self.delay = delay
        self.calls = 0

    async def recognize(self, image: np.ndarray) -> str:
        self.calls += 1
        if self.delay:
            await asyncio.sleep(self.delay)
        return self.text

    async def health_check(self) -> bool:
        return True


class FakeWindows(WindowReader):
    def __init__(self, window: WindowInfo) -> None:
        self.window = window

    def read(self) -> WindowInfo:
        return self.window


def _is_empty(path: Path) -> bool:
    return not any(path.iterdir())


def _frame(value: int) -> np.ndarray:
    return np.full((40, 60, 4), value, dtype=np.uint8)


async def _watcher(
    *,
    enabled: bool = True,
    paused: bool = False,
    excluded: list[str] | None = None,
    frames: list[np.ndarray] | None = None,
    save: bool = False,
    screenshot_dir: Path | None = None,
    ocr: FakeOcr | None = None,
    window: WindowInfo | None = None,
    own_rects: list[tuple[int, int, int, int]] | None = None,
    force_analysis_seconds: float = 0,
    clock: FakeClock | None = None,
):
    bus = EventBus()
    bus.start()
    state = StateManager(bus)
    await state.set_state(AppState.IDLE)
    capture = FakeCapture(frames or [_frame(10), _frame(10)])
    engine = ocr or FakeOcr()
    holder: dict[str, ScreenWatcher] = {}
    analyzer = ScreenAnalyzer(
        bus,
        state,
        engine,
        summary_max_chars=40,
        still_allowed=lambda: holder["watcher"].still_allowed(),
    )
    watcher = ScreenWatcher(
        bus,
        capture,
        ChangeDetector(0.04),
        analyzer,
        FakeWindows(window or WindowInfo("Editor", "C:/Apps/editor.exe")),
        enabled=enabled,
        excluded_applications=excluded or [],
        analyze_on_significant_change=True,
        save_screenshots=save,
        is_paused=lambda: paused,
        screenshot_dir=screenshot_dir or Path("data/screenshots-test"),
        own_rects=lambda: list(own_rects or []),
        force_analysis_seconds=force_analysis_seconds,
        clock=clock,
    )
    holder["watcher"] = watcher
    return bus, state, watcher, capture, engine, analyzer


async def test_quiet_screen_stretches_capture_interval() -> None:
    bus, _state, watcher, _capture, _ocr, _analyzer = await _watcher(
        frames=[_frame(10), _frame(10), _frame(10)]
    )
    try:
        await watcher.tick()
        base = watcher.current_interval
        await watcher.tick()
        await watcher.tick()
        assert watcher.current_interval > base
        assert watcher.current_interval <= 8.0
    finally:
        await bus.close()


async def test_minor_change_does_not_request_ocr() -> None:
    bus, _state, watcher, _capture, ocr, analyzer = await _watcher(frames=[_frame(10), _frame(11)])
    try:
        await watcher.tick()
        first = analyzer.last_frame
        assert first is not None
        await watcher.tick()
        assert ocr.calls == 1
        assert analyzer.last_frame is not None
        assert analyzer.last_frame[0, 0, 0] == 11
        assert not np.array_equal(analyzer.last_frame, first)
    finally:
        await bus.close()


async def test_disabled_or_paused_does_not_capture() -> None:
    bus, _state, watcher, capture, _ocr, _analyzer = await _watcher(enabled=False)
    try:
        await watcher.tick()
        assert capture.calls == 0
    finally:
        await bus.close()

    bus, _state, watcher, capture, _ocr, _analyzer = await _watcher(paused=True)
    try:
        await watcher.tick()
        assert capture.calls == 0
    finally:
        await bus.close()


async def test_excluded_application_is_not_captured() -> None:
    bus, _state, watcher, capture, ocr, _analyzer = await _watcher(excluded=["editor.exe"])
    try:
        await watcher.tick()
        assert capture.calls == 0
        assert ocr.calls == 0
    finally:
        await bus.close()


async def test_screenshots_are_not_written_by_default(tmp_path: Path) -> None:
    bus, _state, watcher, _capture, _ocr, _analyzer = await _watcher(
        screenshot_dir=tmp_path, save=False
    )
    try:
        await watcher.tick()
        assert _is_empty(tmp_path)
    finally:
        await bus.close()


async def test_summary_is_short_and_has_no_pixels() -> None:
    bus, _state, watcher, _capture, _ocr, _analyzer = await _watcher(
        ocr=FakeOcr("palabra " * 40),
    )
    summaries: list[ScreenAnalysisCompleted] = []
    done = asyncio.Event()

    async def on_summary(event: BaseEvent) -> None:
        assert isinstance(event, ScreenAnalysisCompleted)
        summaries.append(event)
        done.set()

    bus.subscribe(EventType.SCREEN_ANALYSIS_COMPLETED, on_summary)
    try:
        await watcher.tick()
        async with asyncio.timeout(1):
            await done.wait()
        assert summaries
        assert "Texto:" in summaries[0].summary
        assert len(summaries[0].summary) < 120
        assert not hasattr(summaries[0], "image")
    finally:
        await bus.close()


async def test_pause_discards_late_analysis() -> None:
    ocr = FakeOcr(delay=0.05)
    bus, _state, watcher, _capture, _engine, _analyzer = await _watcher(ocr=ocr)
    published: list[str] = []

    async def on_summary(event: BaseEvent) -> None:
        published.append("yes")

    bus.subscribe(EventType.SCREEN_ANALYSIS_COMPLETED, on_summary)
    try:
        task = asyncio.create_task(watcher.tick())
        await asyncio.sleep(0.01)
        watcher.enabled = False
        await task
        await bus._queue.join()
        assert published == []
    finally:
        await bus.close()


def test_mask_regions_clips_to_the_frame() -> None:
    frame = np.full((10, 12, 4), 40, dtype=np.uint8)
    mask_regions(frame, [(-4, -2, 3, 4), (8, 6, 20, 20), (30, 30, 40, 40)], (0, 0))
    assert np.all(frame[0:4, 0:3] == 0)
    assert np.all(frame[6:10, 8:12] == 0)
    assert frame[5, 5, 0] == 40
    assert frame[0, 4, 0] == 40


async def test_own_foreground_window_updates_frame_without_analysis() -> None:
    bus, _state, watcher, capture, ocr, analyzer = await _watcher(
        frames=[_frame(10), _frame(40)],
        own_rects=[(2, 1, 8, 5)],
        window=WindowInfo("Editor", "C:/Apps/editor.exe"),
    )
    changes: list[ApplicationChanged] = []

    async def on_app(event: BaseEvent) -> None:
        assert isinstance(event, ApplicationChanged)
        changes.append(event)

    bus.subscribe(EventType.APPLICATION_CHANGED, on_app)
    try:
        await watcher.tick()
        await asyncio.sleep(0.05)
        assert ocr.calls == 1
        assert len(changes) == 1
        watcher._windows.window = WindowInfo(  # type: ignore[attr-defined]
            "LocalCompanion",
            "python.exe",
            pid=os.getpid(),
        )
        await watcher.tick()
        await asyncio.sleep(0.05)
        assert capture.calls == 2
        assert ocr.calls == 1
        assert len(changes) == 1
        assert analyzer.last_frame is not None
        assert np.all(analyzer.last_frame[1:5, 2:8] == 0)
        assert analyzer.last_frame[0, 0, 0] == 40
        watcher._windows.window = WindowInfo("Editor", "C:/Apps/editor.exe")  # type: ignore[attr-defined]
        await watcher.tick()
        await asyncio.sleep(0.05)
        assert len(changes) == 1
    finally:
        await bus.close()


async def test_own_windows_are_masked_before_ocr() -> None:
    ocr = FakeOcr()
    seen: list[np.ndarray] = []

    async def recognize(image: np.ndarray) -> str:
        seen.append(np.array(image, copy=True))
        ocr.calls += 1
        return ocr.text

    ocr.recognize = recognize  # type: ignore[method-assign]
    bus, _state, watcher, _capture, _engine, analyzer = await _watcher(
        frames=[_frame(90)],
        ocr=ocr,
        own_rects=[(2, 1, 8, 5)],
    )
    try:
        await watcher.tick()
        assert seen
        assert np.all(seen[0][1:5, 2:8] == 0)
        assert seen[0][0, 0, 0] == 90
        assert analyzer.last_frame is not None
        assert np.all(analyzer.last_frame[1:5, 2:8] == 0)
    finally:
        await bus.close()


async def test_periodic_analysis_runs_when_the_change_is_minor() -> None:
    clock = FakeClock()
    bus, _state, watcher, _capture, ocr, _analyzer = await _watcher(
        frames=[_frame(10), _frame(10), _frame(10)],
        force_analysis_seconds=60,
        clock=clock,
    )
    reasons: list[str] = []

    async def on_request(event: BaseEvent) -> None:
        assert isinstance(event, ScreenAnalysisRequested)
        reasons.append(event.reason)

    bus.subscribe(EventType.SCREEN_ANALYSIS_REQUESTED, on_request)
    try:
        await watcher.tick()
        await bus._queue.join()
        assert ocr.calls == 1
        clock.advance(30)
        await watcher.tick()
        await bus._queue.join()
        assert ocr.calls == 1
        clock.advance(30)
        await watcher.tick()
        await bus._queue.join()
        assert ocr.calls == 2
        assert reasons[-1] == "periodic"
    finally:
        await bus.close()


async def test_active_window_rect_is_passed_to_capture() -> None:
    window = WindowInfo("Hades", "C:/Games/Hades.exe", pid=8, rect=(20, 30, 420, 330))
    bus, _state, watcher, capture, ocr, analyzer = await _watcher(window=window)
    try:
        await watcher.tick()
        assert capture.last_region == (20, 30, 420, 330)
        snapshot = await watcher.refresh_for_turn()
        assert snapshot is not None
        assert snapshot.application == "Hades.exe"
        assert snapshot.title == "Hades"
        assert "hola pantalla" in snapshot.ocr_text
        assert ocr.calls == 2
        assert analyzer.last_frame is not None
        assert capture.calls == 2
    finally:
        await bus.close()


async def test_jit_refresh_does_not_publish_analysis() -> None:
    bus, _state, watcher, _capture, ocr, _analyzer = await _watcher()
    published: list[str] = []

    async def on_summary(event: BaseEvent) -> None:
        published.append("yes")

    bus.subscribe(EventType.SCREEN_ANALYSIS_COMPLETED, on_summary)
    try:
        snapshot = await watcher.refresh_for_turn()
        await bus._queue.join()
        assert snapshot is not None
        assert ocr.calls == 1
        assert published == []
        assert "Aplicación activa: editor.exe" in snapshot.summary
    finally:
        await bus.close()


async def test_periodic_analysis_stays_off_when_disabled() -> None:
    clock = FakeClock()
    bus, _state, watcher, _capture, ocr, _analyzer = await _watcher(
        frames=[_frame(10), _frame(10)],
        force_analysis_seconds=0,
        clock=clock,
    )
    try:
        await watcher.tick()
        clock.advance(120)
        await watcher.tick()
        assert ocr.calls == 1
    finally:
        await bus.close()
