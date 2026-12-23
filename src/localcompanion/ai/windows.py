"""Comparación de ventanas para decidir si un comentario sigue siendo válido."""

from __future__ import annotations

from pathlib import Path

from localcompanion.ai.ports import WindowView


def window_changed_drastically(previous: WindowView, current: WindowView) -> bool:
    """Un cambio de proceso o de PID invalida un comentario de iniciativa."""
    if previous.pid and current.pid and previous.pid != current.pid:
        return True
    left = Path(previous.executable).stem.strip().lower()
    right = Path(current.executable).stem.strip().lower()
    if left and right and left != right:
        return True
    return False
