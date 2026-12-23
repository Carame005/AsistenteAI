"""Comparación de ventanas para decidir si un comentario sigue siendo válido."""

from __future__ import annotations

from pathlib import Path

from localcompanion.ai.ports import WindowView

# Alt+Tab, la barra de tareas y el escritorio llegan como explorer.exe.
_SHELL_STEMS = frozenset({"explorer"})


def is_shell_window(window: WindowView) -> bool:
    """True si el primer plano es el escritorio o el cambio de ventanas de Windows."""
    return Path(window.executable).stem.strip().lower() in _SHELL_STEMS


def window_changed_drastically(previous: WindowView, current: WindowView) -> bool:
    """Un cambio de proceso o de PID invalida un comentario de iniciativa."""
    if previous.pid and current.pid and previous.pid != current.pid:
        return True
    left = Path(previous.executable).stem.strip().lower()
    right = Path(current.executable).stem.strip().lower()
    if left and right and left != right:
        return True
    return False
