"""Reinicio del llama-server de LocalCompanion. No detiene procesos ajenos."""

from __future__ import annotations

import json
import logging
import os
import socket
import subprocess
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from localcompanion.ai.model_choice import KNOWN_MODEL_FILES
from localcompanion.core.launch_session import (
    LaunchSession,
    load_launch_session,
    save_launch_session,
)

logger = logging.getLogger(__name__)

CREATE_NEW_CONSOLE = 0x00000010
_server_console: subprocess.Popen[bytes] | None = None
PORT_FREE_SECONDS = 30
_RESTART_LOCK = threading.Lock()


class ModelSwitchError(RuntimeError):
    """El cambio de modelo no se pudo aplicar."""


@dataclass(frozen=True)
class PortOwner:
    pid: int
    owned: bool


def port_from_base_url(base_url: str) -> int:
    parsed = urlparse(base_url)
    if parsed.port is not None:
        return parsed.port
    return 8090


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def inspect_port(port: int) -> PortOwner | None:
    """Identifica quién escucha. No devuelve la línea de comandos: puede llevar la clave."""
    names = ",".join(f"'{name}'" for name in KNOWN_MODEL_FILES)
    script = f"""
$conn = Get-NetTCPConnection -LocalPort {port} -State Listen -ErrorAction SilentlyContinue |
    Select-Object -First 1
if (-not $conn) {{ '{{"pid":0,"owned":false}}'; exit 0 }}
$proc = Get-CimInstance Win32_Process -Filter "ProcessId=$($conn.OwningProcess)"
$owned = $false
if ($proc -and $proc.Name -eq 'llama-server.exe' -and $proc.CommandLine) {{
    foreach ($name in @({names})) {{
        if ($proc.CommandLine.Contains($name)) {{ $owned = $true }}
    }}
}}
@{{ pid = [int]$conn.OwningProcess; owned = $owned }} | ConvertTo-Json -Compress
"""
    try:
        completed = subprocess.run(
            ["powershell.exe", "-NoProfile", "-Command", script],
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ModelSwitchError(
            "No se pudo comprobar qué proceso usa el puerto del modelo."
        ) from exc
    if completed.returncode != 0:
        raise ModelSwitchError("No se pudo comprobar qué proceso usa el puerto del modelo.")
    try:
        raw = json.loads(completed.stdout.strip() or "{}")
    except json.JSONDecodeError as exc:
        raise ModelSwitchError(
            "No se pudo comprobar qué proceso usa el puerto del modelo."
        ) from exc
    pid = int(raw.get("pid") or 0)
    if pid <= 0:
        return None
    return PortOwner(pid=pid, owned=bool(raw.get("owned")))


def read_api_key(root: Path, env_name: str) -> str:
    from_env = os.environ.get(env_name, "").strip()
    if from_env:
        return from_env
    path = root / "data" / "llm_api_key.txt"
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8").strip()


def _stop_tree(pid: int) -> None:
    if pid <= 0:
        return
    subprocess.run(
        ["taskkill.exe", "/PID", str(pid), "/T", "/F"],
        capture_output=True,
        text=True,
        check=False,
    )


def stop_owned_server(
    port: int,
    *,
    session_path: Path,
    inspect=inspect_port,
    stop_tree=_stop_tree,
    in_use=port_in_use,
) -> None:
    owner = inspect(port)
    if owner is None and not in_use(port):
        return
    if owner is None or not owner.owned:
        raise ModelSwitchError(
            "El puerto del modelo lo usa un proceso que no es el servidor de LocalCompanion."
        )
    session = load_launch_session(session_path)
    if session is not None:
        stop_tree(session.llm_console_pid)
    if in_use(port):
        stop_tree(owner.pid)
    deadline = time.monotonic() + PORT_FREE_SECONDS
    while in_use(port):
        if time.monotonic() >= deadline:
            raise ModelSwitchError("El servidor anterior no liberó el puerto a tiempo.")
        time.sleep(0.25)


def start_server(
    root: Path,
    model: Path,
    *,
    port: int,
    api_key: str,
    session_path: Path,
    gpu_layers: str = "auto",
) -> int:
    script = root / "server" / "start-llm.ps1"
    if not script.is_file():
        raise ModelSwitchError(
            "No está server\\start-llm.ps1. La elección se puede guardar, "
            "pero este arranque no puede reiniciar el servidor."
        )
    env = os.environ.copy()
    env["LOCALCOMPANION_MODEL"] = str(model)
    env["LOCALCOMPANION_LLM_API_KEY"] = api_key
    env["LOCALCOMPANION_LLM_PORT"] = str(port)
    env["LOCALCOMPANION_GPU_LAYERS"] = gpu_layers if gpu_layers in {"auto", "0"} else "auto"
    global _server_console
    process = subprocess.Popen(
        [
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-NoExit",
            "-File",
            str(script),
        ],
        cwd=root,
        env=env,
        creationflags=CREATE_NEW_CONSOLE,
    )
    _server_console = process
    session = load_launch_session(session_path)
    if session is not None:
        save_launch_session(
            LaunchSession(llm_console_pid=process.pid, app_console_pid=session.app_console_pid),
            session_path,
        )
    logger.info("Servidor del modelo reiniciado puerto=%s capas=%s", port, gpu_layers)
    return process.pid


def restart_server(
    root: Path,
    model: Path,
    *,
    port: int,
    api_key_env: str,
    session_path: Path,
    gpu_layers: str = "auto",
) -> None:
    if not model.is_file():
        raise ModelSwitchError("Ese modelo no está descargado.")
    api_key = read_api_key(root, api_key_env)
    if not api_key:
        raise ModelSwitchError("Falta la clave local del modelo.")
    with _RESTART_LOCK:
        stop_owned_server(port, session_path=session_path)
        start_server(
            root,
            model,
            port=port,
            api_key=api_key,
            session_path=session_path,
            gpu_layers=gpu_layers,
        )
