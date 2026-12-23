"""Estado de la GPU y capas del modelo en GPU, para el log de diagnóstico."""

from __future__ import annotations

import logging
import re
import subprocess
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger(__name__)

_OFFLOAD = re.compile(r"offloaded\s+(\d+)\s*/\s*(\d+)\s+layers to GPU", re.IGNORECASE)
_TAIL_BYTES = 65_536
_MAX_PROCESSES = 8
_SMI_TIMEOUT_SECONDS = 5

Runner = Callable[..., subprocess.CompletedProcess[str]]


@dataclass(frozen=True)
class GpuSnapshot:
    """Lectura puntual de la GPU. Los campos ya vienen listos para el log."""

    name: str
    utilization: str
    used_mb: str
    total_mb: str
    processes: tuple[str, ...]


def log_gpu_status(server_log: Path, *, run: Runner = subprocess.run) -> None:
    """Anota GPU, procesos y si el servidor dejó las capas en GPU. No lanza."""
    try:
        snapshot = read_gpu_snapshot(run=run)
    except Exception:
        logger.info("GPU no disponible motivo=error")
        snapshot = None
    else:
        if snapshot is None:
            logger.info("GPU no disponible motivo=nvidia-smi")
        else:
            processes = ",".join(snapshot.processes) if snapshot.processes else "ninguno"
            logger.info(
                "GPU nombre=%s uso=%s vram_mb=%s/%s procesos=%s",
                snapshot.name,
                snapshot.utilization,
                snapshot.used_mb,
                snapshot.total_mb,
                processes,
            )
    logger.info("LLM servidor %s", describe_server_log(server_log))


def read_gpu_snapshot(*, run: Runner = subprocess.run) -> GpuSnapshot | None:
    """Consulta nvidia-smi. None si no hay GPU NVIDIA o la consulta falla."""
    gpu = _run_smi(
        run,
        [
            "nvidia-smi",
            "--query-gpu=name,utilization.gpu,memory.used,memory.total",
            "--format=csv,noheader,nounits",
        ],
    )
    if gpu is None:
        return None
    first = gpu.strip().splitlines()[0]
    parts = [part.strip() for part in first.split(",")]
    if len(parts) < 4:
        return None
    processes = _read_processes(run)
    return GpuSnapshot(
        name=parts[0] or "desconocida",
        utilization=_clean_metric(parts[1]),
        used_mb=_clean_metric(parts[2]),
        total_mb=_clean_metric(parts[3]),
        processes=processes,
    )


def describe_server_log(path: Path) -> str:
    """Resume el log del servidor: si existe, su edad y las capas en GPU."""
    if not path.is_file():
        return f"log=ausente ruta={path.as_posix()}"
    try:
        age_s = max(0, int(time.time() - path.stat().st_mtime))
        offload = _read_offload(path)
    except OSError:
        return f"log=ilegible ruta={path.as_posix()}"
    layers = offload if offload is not None else "sin_linea"
    return f"log=presente offload={layers} edad_s={age_s}"


def _read_processes(run: Runner) -> tuple[str, ...]:
    raw = _run_smi(
        run,
        [
            "nvidia-smi",
            "--query-compute-apps=pid,process_name,used_gpu_memory",
            "--format=csv,noheader,nounits",
        ],
    )
    if not raw:
        return ()
    found: list[str] = []
    for line in raw.splitlines():
        parts = [part.strip() for part in line.split(",")]
        if len(parts) < 2:
            continue
        pid = parts[0]
        name = Path(parts[1]).name or "desconocido"
        memory = _clean_metric(parts[2]) if len(parts) > 2 else "?"
        found.append(f"{name}:{pid}:{memory}")
        if len(found) >= _MAX_PROCESSES:
            break
    return tuple(found)


def _read_offload(path: Path) -> str | None:
    size = path.stat().st_size
    with path.open("rb") as handle:
        if size > _TAIL_BYTES:
            handle.seek(size - _TAIL_BYTES)
        text = handle.read().decode("utf-8", errors="replace")
    matches = list(_OFFLOAD.finditer(text))
    if not matches:
        return None
    last = matches[-1]
    return f"{last.group(1)}/{last.group(2)}"


def _run_smi(run: Runner, command: list[str]) -> str | None:
    try:
        completed = run(
            command,
            capture_output=True,
            text=True,
            timeout=_SMI_TIMEOUT_SECONDS,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if completed.returncode != 0 or not completed.stdout.strip():
        return None
    return completed.stdout


def _clean_metric(value: str) -> str:
    cleaned = value.strip().strip("[]")
    if not cleaned or cleaned.upper() == "N/A":
        return "?"
    return cleaned
