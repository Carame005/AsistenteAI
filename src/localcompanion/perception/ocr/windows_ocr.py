"""OCR integrado de Windows."""

from __future__ import annotations

import asyncio
import logging

import numpy as np

from localcompanion.perception.ocr.base import OcrEngine

logger = logging.getLogger(__name__)


class WindowsOcrEngine(OcrEngine):
    """Usa Windows.Media.Ocr. Una sola llamada recognize_async a la vez."""

    def __init__(self, language: str = "es") -> None:
        self._language = language
        self._lock = asyncio.Lock()
        self._engine = None
        self._unavailable = False

    async def recognize(self, image: np.ndarray) -> str:
        async with self._lock:
            engine = self._ensure_engine()
            if engine is None:
                return ""
            bitmap = _to_bitmap(image)
            result = await engine.recognize_async(bitmap)
            text = str(getattr(result, "text", "") or "")
            logger.debug("OCR de Windows caracteres=%s", len(text))
            return text

    async def health_check(self) -> bool:
        return self._ensure_engine() is not None

    def _ensure_engine(self):
        if self._engine is not None or self._unavailable:
            return self._engine
        try:
            from winrt.windows.globalization import Language
            from winrt.windows.media.ocr import OcrEngine as WinOcrEngine
        except ImportError:
            logger.error("Los paquetes WinRT de OCR no están disponibles")
            self._unavailable = True
            return None
        candidates = [self._language]
        if self._language == "es":
            candidates.append("es-ES")
        for tag in candidates:
            language = Language(tag)
            if WinOcrEngine.is_language_supported(language):
                engine = WinOcrEngine.try_create_from_language(language)
                if engine is not None:
                    self._engine = engine
                    logger.info("OCR de Windows listo idioma=%s", tag)
                    return engine
        logger.error("El idioma OCR %s no está instalado en Windows", self._language)
        self._unavailable = True
        return None


def _to_bitmap(image: np.ndarray):
    from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
    from winrt.windows.storage.streams import DataWriter

    frame = np.asarray(image)
    if frame.ndim != 3 or frame.shape[2] < 3:
        raise ValueError("La captura debe ser una imagen en color")
    if frame.shape[2] == 4:
        bgra = np.ascontiguousarray(frame, dtype=np.uint8)
    else:
        rgb = frame[..., :3]
        alpha = np.full(rgb.shape[:2] + (1,), 255, dtype=np.uint8)
        bgra = np.ascontiguousarray(np.concatenate([rgb[..., ::-1], alpha], axis=2))
    height, width = bgra.shape[:2]
    writer = DataWriter()
    writer.write_bytes(bgra.tobytes())
    return SoftwareBitmap.create_copy_from_buffer(
        writer.detach_buffer(),
        BitmapPixelFormat.BGRA8,
        width,
        height,
    )
