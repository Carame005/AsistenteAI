"""Ventana en primer plano mediante la API de Windows."""

from __future__ import annotations

import ctypes
import logging
import os
from ctypes import wintypes
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
_DWMWA_EXTENDED_FRAME_BOUNDS = 9
_MIN_WINDOW_SIDE = 80

Rect = tuple[int, int, int, int]


@dataclass(frozen=True)
class WindowInfo:
    title: str
    executable: str
    pid: int = 0
    hwnd: int = field(default=0, compare=False)
    rect: Rect | None = field(default=None, compare=False)


def executable_name(window: WindowInfo) -> str:
    """Nombre del ejecutable, sin la ruta."""
    name = Path(window.executable).name.strip()
    return name or window.executable.strip()


def process_stem(executable: str) -> str:
    """Nombre de archivo sin extensión, en minúsculas."""
    return Path(executable).stem.strip().lower()


class WindowReader:
    """Lee título, ejecutable y rectángulo. Si falla, devuelve datos vacíos."""

    def read(self) -> WindowInfo:
        try:
            return _read_foreground()
        except Exception:
            logger.debug("No se pudo leer la ventana activa", exc_info=True)
            return WindowInfo(title="", executable="")


def is_excluded(window: WindowInfo, excluded: list[str]) -> bool:
    names = {item.strip().lower() for item in excluded if item.strip()}
    if not names:
        return False
    executable = Path(window.executable).name.lower()
    title = window.title.lower()
    return executable in names or any(name in title for name in names)


def usable_rect(rect: Rect | None, *, min_side: int = _MIN_WINDOW_SIDE) -> Rect | None:
    """Descarta rectángulos vacíos o demasiado pequeños para una captura útil."""
    if rect is None:
        return None
    left, top, right, bottom = rect
    if right - left < min_side or bottom - top < min_side:
        return None
    return rect


def list_visible_windows() -> list[WindowInfo]:
    """Ventanas visibles con título, ejecutable y rectángulo. Vacía si falla."""
    user32 = ctypes.windll.user32
    found: list[WindowInfo] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _collect(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buffer = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buffer, length + 1)
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        rect = _window_rect(int(hwnd))
        if usable_rect(rect) is None:
            return True
        found.append(
            WindowInfo(
                title=buffer.value,
                executable=_executable_for_pid(int(pid.value)),
                pid=int(pid.value),
                hwnd=int(hwnd),
                rect=rect,
            )
        )
        return True

    try:
        user32.EnumWindows(_collect, 0)
    except Exception:
        logger.debug("No se pudieron enumerar las ventanas visibles", exc_info=True)
        return []
    return found


def own_window_rects() -> list[Rect]:
    """Rectángulos en píxeles físicos de las ventanas visibles de este proceso."""
    user32 = ctypes.windll.user32
    own_pid = os.getpid()
    rects: list[Rect] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def _collect(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value != own_pid:
            return True
        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            return True
        if rect.right > rect.left and rect.bottom > rect.top:
            rects.append((rect.left, rect.top, rect.right, rect.bottom))
        return True

    try:
        user32.EnumWindows(_collect, 0)
    except Exception:
        logger.debug("No se pudieron enumerar las ventanas propias", exc_info=True)
        return []
    return rects


def _window_rect(hwnd: int) -> Rect | None:
    user32 = ctypes.windll.user32
    if user32.IsIconic(hwnd):
        return None
    rect = wintypes.RECT()
    try:
        dwmapi = ctypes.windll.dwmapi
        result = dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(hwnd),
            _DWMWA_EXTENDED_FRAME_BOUNDS,
            ctypes.byref(rect),
            ctypes.sizeof(rect),
        )
        if result == 0 and rect.right > rect.left and rect.bottom > rect.top:
            return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))
    except Exception:
        logger.debug("No se pudo leer el marco extendido de la ventana", exc_info=True)
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    if rect.right <= rect.left or rect.bottom <= rect.top:
        return None
    return (int(rect.left), int(rect.top), int(rect.right), int(rect.bottom))


def _read_foreground() -> WindowInfo:
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return WindowInfo(title="", executable="")
    length = user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return WindowInfo(
        title=buffer.value,
        executable=_executable_for_pid(int(pid.value)),
        pid=int(pid.value),
        hwnd=int(hwnd),
        rect=_window_rect(int(hwnd)),
    )


def _executable_for_pid(pid: int) -> str:
    if pid <= 0:
        return ""
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(32768)
        path_buffer = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, path_buffer, ctypes.byref(size)):
            return path_buffer.value
    finally:
        kernel32.CloseHandle(handle)
    return ""

