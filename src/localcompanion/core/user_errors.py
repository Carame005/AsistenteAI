"""Mensajes de error comprensibles para la interfaz."""

from __future__ import annotations

_BY_ORIGIN = {
    "llm": "No se pudo hablar con el modelo local. Comprueba que el servidor esté en marcha.",
    "tts": "La voz no está disponible. El chat de texto sigue activo.",
    "stt": "El micrófono o la transcripción no están disponibles.",
    "ocr": "No se pudo leer el texto de la pantalla. El resto de la aplicación sigue activo.",
    "memory": "No se pudo guardar o leer la memoria. La base de datos puede estar ocupada.",
    "database": "No se pudo abrir la memoria. Esta sesión puede no guardarse.",
    "conversation": "La respuesta no se pudo completar. Puedes reintentarlo.",
    "screen-watch": "La observación de pantalla falló en este ciclo. Se volverá a intentar.",
    "llm-health": "No se pudo comprobar el estado del modelo local.",
}


def user_message(origin: str, message: str) -> str:
    """Devuelve un texto claro. Si no hay causa conocida, conserva el mensaje."""
    friendly = _BY_ORIGIN.get(origin)
    if friendly:
        return friendly
    text = message.strip()
    return text or "Ha ocurrido un error. El detalle está en el registro."
