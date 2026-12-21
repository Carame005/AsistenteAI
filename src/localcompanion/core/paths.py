"""Rutas de la aplicación en desarrollo y junto al ejecutable."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def writable_root() -> Path:
    """Carpeta donde viven datos, voces, modelos y logs."""
    if frozen():
        return Path(sys.executable).resolve().parent
    return Path.cwd()


def prepare_runtime() -> Path:
    """Si el proceso está empaquetado, trabaja junto al ejecutable."""
    root = writable_root()
    if frozen():
        os.chdir(root)
        for name in ("data", "voices", "models", "logs"):
            (root / name).mkdir(parents=True, exist_ok=True)
    return root


def resource_path(*parts: str) -> Path:
    """Busca un recurso junto al ejecutable y, si falta, en el paquete."""
    relative = Path(*parts)
    beside = writable_root() / relative
    if beside.exists() or not frozen():
        return beside
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle:
        packed = Path(bundle) / relative
        if packed.exists():
            return packed
    return beside
