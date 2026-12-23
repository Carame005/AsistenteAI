"""Abre el servidor del modelo y LocalCompanion, cada uno en su terminal."""

from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

CREATE_NEW_CONSOLE = 0x00000010
DEFAULT_MODEL = Path("models") / "llm" / "gemma-4-E4B_q4_0-it.gguf"
Q6_MODEL = Path("models") / "llm" / "google_gemma-4-E4B-it-Q6_K.gguf"
Q8_MODEL = Path("models") / "llm" / "gemma-4-E4B-it-Q8_0.gguf"
MODEL_CANDIDATES = (DEFAULT_MODEL, Q6_MODEL, Q8_MODEL)
KEY_FILE = Path("data") / "llm_api_key.txt"
SESSION_FILE = Path("data") / "launch_session.json"
CHOICE_FILE = Path("data") / "model_choice.json"
LLM_PORT = 8090
MODEL_BY_QUANT = {
    "q4": DEFAULT_MODEL,
    "q6": Q6_MODEL,
    "q8": Q8_MODEL,
}


def repo_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.3)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def read_saved_key(root: Path) -> str:
    path = root / KEY_FILE
    if not path.is_file():
        return ""
    return path.read_text(encoding="utf-8").strip()


def save_key(root: Path, key: str) -> None:
    path = root / KEY_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(key, encoding="utf-8")


def ask_key() -> str:
    import tkinter as tk
    from tkinter import simpledialog

    window = tk.Tk()
    window.withdraw()
    value = simpledialog.askstring(
        "LocalCompanion",
        "Clave local del modelo.\nSe guarda solo en data/llm_api_key.txt.",
        show="*",
    )
    window.destroy()
    return "" if value is None else value.strip()


def show_error(message: str) -> None:
    import ctypes

    ctypes.windll.user32.MessageBoxW(None, message, "LocalCompanion", 0x10)


def saved_quant(root: Path) -> str:
    path = root / CHOICE_FILE
    if not path.is_file():
        return ""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ""
    quant = raw.get("quant") if isinstance(raw, dict) else None
    return quant if isinstance(quant, str) else ""


def resolve_model(root: Path) -> Path | None:
    configured = os.environ.get("LOCALCOMPANION_MODEL", "").strip()
    if configured:
        candidate = Path(configured)
        return candidate if candidate.is_file() else None

    saved = MODEL_BY_QUANT.get(saved_quant(root))
    if saved is not None and (root / saved).is_file():
        return root / saved

    # Si hay varios modelos y no hay elección guardada, se usa Q4_0.
    for candidate in MODEL_CANDIDATES:
        path = root / candidate
        if path.is_file():
            return path
    return None


def resolve_key(root: Path) -> str:
    for candidate in (
        os.environ.get("LOCALCOMPANION_LLM_API_KEY", "").strip(),
        read_saved_key(root),
    ):
        if candidate:
            return candidate
    key = ask_key()
    if key:
        save_key(root, key)
    return key


def start_console(root: Path, script: Path, env: dict[str, str], *, stay_open: bool) -> int:
    command = ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass"]
    if stay_open:
        command.append("-NoExit")
    command.extend(["-File", str(script)])
    process = subprocess.Popen(
        command,
        cwd=root,
        env=env,
        creationflags=CREATE_NEW_CONSOLE,
    )
    return process.pid


def main() -> int:
    root = repo_root()
    model = resolve_model(root)
    if model is None:
        show_error(
            "No está el modelo. Descárgalo con server\\install-llm.bat (Q4), "
            "server\\install-llm-q6.bat (Q6) o server\\install-llm-q8.bat (Q8), "
            "o define LOCALCOMPANION_MODEL."
        )
        return 1
    if port_in_use(LLM_PORT):
        show_error(
            f"El puerto {LLM_PORT} ya está en uso. Cierra el servidor anterior "
            "antes de volver a arrancar."
        )
        return 1
    key = resolve_key(root)
    if not key:
        show_error("Hace falta la clave local del modelo.")
        return 1

    env = os.environ.copy()
    env["LOCALCOMPANION_MODEL"] = str(model)
    env["LOCALCOMPANION_LLM_API_KEY"] = key
    llm_pid = start_console(root, root / "server" / "start-llm.ps1", env, stay_open=True)
    app_pid = start_console(root, root / "scripts" / "start-app.ps1", env, stay_open=False)
    session = root / SESSION_FILE
    session.parent.mkdir(parents=True, exist_ok=True)
    session.write_text(
        json.dumps(
            {"llm_console_pid": llm_pid, "app_console_pid": app_pid},
            indent=2,
        ),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
