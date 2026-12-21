"""Ventana en primer plano mediante la API de Windows."""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


@dataclass(frozen=True)
class WindowInfo:
    title: str
    executable: str


class WindowReader:
    """Lee título y ejecutable. Si falla, devuelve datos vacíos."""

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


def _read_foreground() -> WindowInfo:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return WindowInfo(title="", executable="")
    length = user32.GetWindowTextLengthW(hwnd)
    buffer = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buffer, length + 1)
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    executable = ""
    handle = kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid.value)
    if handle:
        try:
            size = wintypes.DWORD(32768)
            path_buffer = ctypes.create_unicode_buffer(size.value)
            if kernel32.QueryFullProcessImageNameW(handle, 0, path_buffer, ctypes.byref(size)):
                executable = path_buffer.value
        finally:
            kernel32.CloseHandle(handle)
    return WindowInfo(title=buffer.value, executable=executable)
