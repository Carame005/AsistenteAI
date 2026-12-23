"""Diagnóstico de GPU para el log."""

from __future__ import annotations

import subprocess
from pathlib import Path

from localcompanion.core.gpu_status import describe_server_log, log_gpu_status, read_gpu_snapshot


class _FakeSmi:
    def __init__(self, gpu: str, processes: str, *, code: int = 0) -> None:
        self.gpu = gpu
        self.processes = processes
        self.code = code

    def __call__(self, command, **_kwargs):  # noqa: ANN001
        query = command[1]
        stdout = self.gpu if "query-gpu" in query else self.processes
        return subprocess.CompletedProcess(command, self.code, stdout, "")


def test_gpu_snapshot_reads_name_memory_and_processes() -> None:
    snapshot = read_gpu_snapshot(
        run=_FakeSmi(
            "NVIDIA GeForce RTX 3060, 41, 8120, 12288\n",
            "9656, D:\\Apps\\llama-server.exe, 5400\n"
            "29892, C:\\Games\\PetitPlanet.exe, [N/A]\n",
        )
    )
    assert snapshot is not None
    assert snapshot.name == "NVIDIA GeForce RTX 3060"
    assert snapshot.used_mb == "8120"
    assert snapshot.total_mb == "12288"
    assert snapshot.processes == (
        "llama-server.exe:9656:5400",
        "PetitPlanet.exe:29892:?",
    )


def test_gpu_snapshot_is_missing_when_nvidia_smi_fails() -> None:
    snapshot = read_gpu_snapshot(run=_FakeSmi("", "", code=1))
    assert snapshot is None


def test_server_log_reports_last_offload(tmp_path: Path) -> None:
    log_path = tmp_path / "llama-server.log"
    log_path.write_text(
        "load_tensors: offloaded 20/33 layers to GPU\n"
        "load_tensors: offloaded 33/33 layers to GPU\n",
        encoding="utf-8",
    )
    summary = describe_server_log(log_path)
    assert "log=presente" in summary
    assert "offload=33/33" in summary


def test_server_log_reports_absence(tmp_path: Path) -> None:
    summary = describe_server_log(tmp_path / "llama-server.log")
    assert summary.startswith("log=ausente")


def test_log_gpu_status_writes_both_lines(tmp_path: Path, caplog) -> None:
    caplog.set_level("INFO")
    log_gpu_status(
        tmp_path / "missing.log",
        run=_FakeSmi("NVIDIA GeForce RTX 3060, 3, 1000, 12288\n", ""),
    )
    text = caplog.text
    assert "GPU nombre=NVIDIA GeForce RTX 3060" in text
    assert "vram_mb=1000/12288" in text
    assert "LLM servidor log=ausente" in text
