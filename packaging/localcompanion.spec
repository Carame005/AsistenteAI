# -*- mode: python ; coding: utf-8 -*-
"""Carpeta ejecutable onedir. Solo para uso personal: Piper es GPL-3.0-or-later."""

from pathlib import Path

from PyInstaller.utils.hooks import collect_all

ROOT = Path(SPECPATH).resolve().parent

datas = [
    (str(ROOT / "config"), "config"),
    (str(ROOT / "assets"), "assets"),
]
binaries = []
hiddenimports = [
    "winrt.windows.media.ocr",
    "winrt.windows.graphics.imaging",
    "winrt.windows.storage.streams",
    "winrt.windows.globalization",
    "qasync",
    "discord",
    "localcompanion.voice.engines.tiny_voca_frontend.text",
    "localcompanion.voice.engines.tiny_voca_frontend.languages.spanish",
    "localcompanion.voice.engines.tiny_voca_frontend.languages.english",
]

for package in (
    "piper_tts",
    "onnxruntime",
    "ctranslate2",
    "faster_whisper",
    "sounddevice",
    "mss",
):
    collected_datas, collected_binaries, collected_hidden = collect_all(package)
    datas += collected_datas
    binaries += collected_binaries
    hiddenimports += collected_hidden

analysis = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT / "src"), str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(analysis.pure)
exe = EXE(
    pyz,
    analysis.scripts,
    [],
    exclude_binaries=True,
    name="LocalCompanion",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
)
coll = COLLECT(
    exe,
    analysis.binaries,
    analysis.datas,
    strip=False,
    upx=False,
    name="LocalCompanion",
)
