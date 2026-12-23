"""Pasa el modelo a CPU cuando un juego deja la GPU ocupada."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable
from pathlib import Path

from localcompanion.ai.llm_server import ModelSwitchError, port_from_base_url, restart_server
from localcompanion.ai.model_choice import model_path, preferred_quant
from localcompanion.core.gpu_status import read_gpu_snapshot
from localcompanion.perception.app_context import classify_kind
from localcompanion.perception.window_info import (
    Rect,
    WindowInfo,
    list_visible_windows,
    process_stem,
)

logger = logging.getLogger(__name__)

GPU_LAYERS = "auto"
CPU_LAYERS = "0"
_HIGH_PERCENT = 90
_LOW_PERCENT = 40
_HOLD_SECONDS = 8.0
_SAMPLE_SECONDS = 2.0

UtilReader = Callable[[], int | None]
GameReader = Callable[[], bool]
BusyReader = Callable[[], bool]
Restart = Callable[[str], None]


class FallbackPolicy:
    """Decide el cambio de capas. No reinicia el servidor."""

    def __init__(
        self,
        *,
        high_percent: int = _HIGH_PERCENT,
        low_percent: int = _LOW_PERCENT,
        hold_seconds: float = _HOLD_SECONDS,
    ) -> None:
        self._high = high_percent
        self._low = low_percent
        self._hold = hold_seconds
        self._high_since: float | None = None
        self._low_since: float | None = None

    def reset(self) -> None:
        self._high_since = None
        self._low_since = None

    def comments_deferred(self, *, util: int | None, on_cpu: bool, switching: bool) -> bool:
        if switching:
            return True
        if on_cpu or util is None:
            return False
        return util >= self._high

    def desired_layers(
        self,
        *,
        now: float,
        util: int | None,
        game_open: bool,
        on_cpu: bool,
        busy: bool,
    ) -> str | None:
        if util is None or busy:
            self.reset()
            return None
        if on_cpu:
            self._high_since = None
            if util > self._low:
                self._low_since = None
                return None
            if self._low_since is None:
                self._low_since = now
                return None
            if now - self._low_since >= self._hold:
                return GPU_LAYERS
            return None
        self._low_since = None
        if not game_open or util < self._high:
            self._high_since = None
            return None
        if self._high_since is None:
            self._high_since = now
            return None
        if now - self._high_since >= self._hold:
            return CPU_LAYERS
        return None


class GpuFallback:
    """Vigila la GPU y reinicia el servidor propio en CPU o de vuelta en GPU."""

    def __init__(
        self,
        root: Path,
        *,
        port: int,
        api_key_env: str,
        session_path: Path,
        contexts_dir: Path,
        busy: BusyReader,
        util_reader: UtilReader | None = None,
        game_reader: GameReader | None = None,
        restart: Restart | None = None,
        clock: Callable[[], float] | None = None,
    ) -> None:
        self._root = root
        self._port = port
        self._api_key_env = api_key_env
        self._session_path = session_path
        self._contexts_dir = contexts_dir
        self._busy = busy
        self._util_reader = util_reader or _read_utilization
        self._game_reader = game_reader or (lambda: game_is_open(contexts_dir))
        self._restart = restart or self._restart_server
        self._clock = clock or time.monotonic
        self._policy = FallbackPolicy()
        self._layers = GPU_LAYERS
        self._switching = False
        self._last_util: int | None = None
        self._lock = asyncio.Lock()
        self._notice: Callable[[str], None] | None = None

    @property
    def gpu_layers(self) -> str:
        return self._layers

    @property
    def sample_seconds(self) -> float:
        return _SAMPLE_SECONDS

    def set_notice(self, notice: Callable[[str], None] | None) -> None:
        self._notice = notice

    def comments_deferred(self) -> bool:
        return self._policy.comments_deferred(
            util=self._last_util,
            on_cpu=self._layers == CPU_LAYERS,
            switching=self._switching,
        )

    async def tick(self) -> None:
        if self._switching:
            return
        util = await asyncio.to_thread(self._util_reader)
        game_open = await asyncio.to_thread(self._game_reader)
        self._last_util = util
        target = self._policy.desired_layers(
            now=self._clock(),
            util=util,
            game_open=game_open,
            on_cpu=self._layers == CPU_LAYERS,
            busy=self._busy(),
        )
        if target is None or target == self._layers or self._busy():
            return
        await self.apply_layers(target, util=util)

    async def apply_layers(self, layers: str, *, util: int | None = None) -> None:
        async with self._lock:
            if layers == self._layers or self._switching:
                return
            self._switching = True
            self._policy.reset()
            reason = "juego_y_gpu_alta" if layers == CPU_LAYERS else "gpu_libre"
            logger.info(
                "GPU respaldo modo=%s motivo=%s uso=%s",
                "cpu" if layers == CPU_LAYERS else "gpu",
                reason,
                "?" if util is None else util,
            )
            self._emit(
                "El juego está usando la GPU. Paso el modelo a la CPU."
                if layers == CPU_LAYERS
                else "La GPU está libre. Vuelvo a poner el modelo en la GPU."
            )
            try:
                await asyncio.to_thread(self._restart, layers)
            except ModelSwitchError as exc:
                logger.warning("No se pudo cambiar las capas del modelo: %s", exc)
                self._emit("No pude cambiar el modelo de sitio. Sigue como estaba.")
                return
            except Exception:
                logger.exception("Fallo al cambiar las capas del modelo")
                self._emit("No pude cambiar el modelo de sitio. Sigue como estaba.")
                return
            finally:
                self._switching = False
            self._layers = layers

    async def restore_gpu(self) -> None:
        if self._layers == GPU_LAYERS:
            return
        await self.apply_layers(GPU_LAYERS)

    def _restart_server(self, layers: str) -> None:
        quant = preferred_quant(self._root)
        if quant is None:
            raise ModelSwitchError("No hay un modelo elegido para cambiar de capas.")
        path = model_path(self._root, quant)
        if path is None or not path.is_file():
            raise ModelSwitchError("El modelo elegido no está descargado.")
        restart_server(
            self._root,
            path,
            port=self._port,
            api_key_env=self._api_key_env,
            session_path=self._session_path,
            gpu_layers=layers,
        )

    def _emit(self, text: str) -> None:
        if self._notice is not None:
            self._notice(text)


def game_is_open(
    contexts_dir: Path,
    *,
    windows: list[WindowInfo] | None = None,
    monitor_rect: Rect | None = None,
) -> bool:
    """True si alguna ventana visible se clasifica como juego."""
    found = list_visible_windows() if windows is None else windows
    monitor = monitor_rect if monitor_rect is not None else _primary_monitor_rect()
    for window in found:
        sheet_kind = _sheet_kind(contexts_dir, window.executable)
        if classify_kind(window, sheet_kind=sheet_kind, monitor_rect=monitor) == "game":
            return True
    return False


def _sheet_kind(contexts_dir: Path, executable: str) -> str | None:
    stem = process_stem(executable)
    if not stem:
        return None
    path = contexts_dir / f"{stem}.md"
    if not path.is_file():
        return None
    try:
        first = path.read_text(encoding="utf-8").splitlines()[:1]
    except OSError:
        return None
    if not first:
        return None
    line = first[0].strip().lower()
    if line.startswith("kind:"):
        kind = line.split(":", 1)[1].strip()
        if kind in {"game", "chat", "other"}:
            return kind
    return None


def _read_utilization() -> int | None:
    snapshot = read_gpu_snapshot()
    if snapshot is None or snapshot.utilization == "?":
        return None
    try:
        return int(snapshot.utilization)
    except ValueError:
        return None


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


def fallback_port(base_url: str) -> int:
    return port_from_base_url(base_url)
