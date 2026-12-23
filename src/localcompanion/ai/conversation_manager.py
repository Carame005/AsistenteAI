"""Orquesta un turno de conversación de texto."""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from collections import deque
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from localcompanion.ai.context_builder import (
    DEFAULT_CONTEXT_CHAR_BUDGET,
    ContextBuilder,
    clip_extra,
    compose_turn_extra,
)
from localcompanion.ai.llm_client import (
    ChatMessage,
    GenerationParams,
    LLMClient,
    LLMError,
    LLMResponseError,
    LLMUnavailable,
)
from localcompanion.ai.ports import (
    ActiveWindowReader,
    ConversationMemory,
    ObservationView,
    WindowView,
)
from localcompanion.ai.prompt_manager import PromptManager
from localcompanion.ai.response_parser import ResponseParser, StreamingEmotionFilter
from localcompanion.ai.user_profile import owner_profile_prompt
from localcompanion.ai.windows import is_shell_window, window_changed_drastically
from localcompanion.core.config import LLMSettings
from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import (
    AIResponseCompleted,
    AIResponseDelta,
    AIResponseStarted,
    BaseEvent,
    ErrorOccurred,
    EventType,
    LLMStatusChanged,
    ScreenAnalysisCompleted,
    UserMessage,
)
from localcompanion.core.logging_setup import private
from localcompanion.core.state_manager import AppState, StateManager

logger = logging.getLogger(__name__)

_IMAGE_NOTE = "La imagen adjunta es la pantalla actual del usuario y puede contener texto parcial."
_IDENTITY_NOTE = (
    "Hay dos imágenes. La primera eres tú, Airi: pelo blanco, mechón verde, "
    "un ojo verde y vestido verde. "
    "Esa primera imagen es solo una referencia: no forma parte de la pantalla, "
    "no la describas y no digas que el usuario te ha puesto en la pantalla. "
    "La segunda imagen es la pantalla. Si el usuario pregunta por la pantalla, "
    "responde con esa segunda imagen. "
    "Solo eres tú si en la pantalla aparece el mismo dibujo de la referencia. "
    "Otro personaje, un VTuber, el avatar del usuario u otro dibujo no eres tú, "
    "aunque se parezca. "
    "Si ese mismo dibujo aparece dentro de otra aplicación, en un avatar o en una foto, "
    "eres tú. No la trates como otra persona. "
    "No comentes la imagen de referencia ni tu propio dibujo del escritorio."
)
_SPOKEN_NOTE = (
    "El usuario está jugando y habla en voz alta; puede estar reaccionando al juego "
    "y no hablarte a ti. Si es una exclamación sobre lo que pasa, reacciona a la "
    "pantalla en una frase, sin preguntarle qué le pasa ni a qué juega."
)
_RECENT_SPONTANEOUS = 5
_STALE_WINDOW_GRACE_SECONDS = 2.0
_OCR_MARK = " | Texto: "
_IMAGE_STATUSES = {400, 415, 422, 500}
_IMAGE_MARKERS = ("image", "vision", "multimodal", "mmproj", "image_url")


@dataclass(frozen=True)
class _HeldDesktopTurn:
    """Un único mensaje de escritorio espera si el LLM atiende otro turno."""

    text: str
    spoken: bool
    message_type: str
    source: str


class ConversationManager:
    """Recibe mensajes, consulta al LLM y publica la respuesta."""

    def __init__(
        self,
        bus: EventBus,
        state: StateManager,
        client: LLMClient,
        settings: LLMSettings,
        *,
        recent_message_limit: int,
        prompt_manager: PromptManager | None = None,
        parser: ResponseParser | None = None,
        memory: ConversationMemory | None = None,
        screen_image: Callable[..., bytes | None] | None = None,
        identity_image: Callable[[], bytes | None] | None = None,
        vision_retry_seconds: float = 300,
        refresh_observation: Callable[[], Awaitable[ObservationView | None]] | None = None,
        window_reader: ActiveWindowReader | None = None,
        observation_enabled: Callable[[], bool] | None = None,
        observation_max_tokens: int = 128,
        owner_profile: str = "",
        persist_memory: Callable[[str, str], bool] | None = None,
        show_owner_profile: Callable[[str, str], bool] | None = None,
        memory_user_id: Callable[[str, str], str] | None = None,
        stale_window_grace_seconds: float = _STALE_WINDOW_GRACE_SECONDS,
        context_char_budget: int = DEFAULT_CONTEXT_CHAR_BUDGET,
    ) -> None:
        self._bus = bus
        self._state = state
        self._client = client
        self._settings = settings
        self._prompts = prompt_manager or PromptManager()
        self._parser = parser or ResponseParser()
        self._recent_message_limit = recent_message_limit
        self._context = ContextBuilder(recent_message_limit)
        self._platform_contexts: dict[tuple[str, str], ContextBuilder] = {}
        self._task: asyncio.Task[None] | None = None
        self._pending_text: str | None = None
        self._llm_available: bool | None = None
        self._llm_detail = ""
        self._closed = False
        self._memory = memory
        self._spontaneous = False
        self._screen_image = screen_image
        self._identity_image = identity_image
        self._vision_available = True
        self._vision_retry_seconds = vision_retry_seconds
        self._vision_paused_until = 0.0
        self._recent_spontaneous: deque[str] = deque(maxlen=_RECENT_SPONTANEOUS)
        self._last_spontaneous_text = ""
        self._pending_spoken = False
        self._last_ocr = ""
        self._image_note = _IMAGE_NOTE
        self.screen_summary = ""
        self._refresh_observation = refresh_observation
        self._window_reader = window_reader
        self._observation_enabled = observation_enabled
        self._observation_max_tokens = observation_max_tokens
        self._snapshot: ObservationView | None = None
        self._turn_window: WindowView | None = None
        self._speech_guard_window: WindowView | None = None
        self._stale_spontaneous = False
        self._stale_window_grace_seconds = max(0.0, stale_window_grace_seconds)
        self._origin_platform = "desktop"
        self._origin_user_id = "local"
        self._origin_channel_id = "desktop"
        self._origin_audience = "private"
        self._origin_display_name = ""
        self._owner_profile = owner_profile.strip()
        self._persist_memory = persist_memory
        self._show_owner_profile = show_owner_profile
        self._memory_user_id = memory_user_id
        self._held_desktop: _HeldDesktopTurn | None = None
        self._context_char_budget = context_char_budget

    def set_screen_image(self, screen_image: Callable[..., bytes | None] | None) -> None:
        self._screen_image = screen_image

    def set_identity_image(self, identity_image: Callable[[], bytes | None] | None) -> None:
        self._identity_image = identity_image

    def set_observation(
        self,
        *,
        refresh_observation: Callable[[], Awaitable[ObservationView | None]] | None,
        window_reader: ActiveWindowReader | None,
        observation_enabled: Callable[[], bool] | None,
        observation_max_tokens: int,
    ) -> None:
        self._refresh_observation = refresh_observation
        self._window_reader = window_reader
        self._observation_enabled = observation_enabled
        self._observation_max_tokens = observation_max_tokens

    def speech_allowed(self) -> bool:
        """La iniciativa no debe hablar si la ventana cambió durante la generación."""
        guarded = self._speech_guard_window
        if guarded is None or self._window_reader is None:
            return True
        current = self._window_reader.read()
        if current.pid and current.pid == os.getpid():
            return True
        if is_shell_window(current):
            return True
        if current.pid and guarded.pid and current.pid == guarded.pid:
            return True
        return not window_changed_drastically(guarded, current)

    def _window_label(self, window: WindowView | None) -> str:
        if window is None:
            return "ninguna"
        name = Path(window.executable).name.strip() or "desconocida"
        return f"{name} pid={window.pid}"

    async def _window_change_persisted(self) -> bool:
        """Un cambio breve de foco no descarta el comentario; uno sostenido sí."""
        if self.speech_allowed():
            return False
        grace = self._stale_window_grace_seconds
        if grace <= 0:
            return True
        deadline = time.monotonic() + grace
        while time.monotonic() < deadline:
            await asyncio.sleep(min(0.25, grace))
            if self.speech_allowed():
                return False
        return not self.speech_allowed()

    @property
    def busy(self) -> bool:
        return self._task is not None and not self._task.done()

    @property
    def pending_text(self) -> str | None:
        return self._pending_text

    @property
    def llm_available(self) -> bool | None:
        return self._llm_available

    @property
    def context(self) -> ContextBuilder:
        return self._context

    def start(self) -> None:
        self._bus.subscribe(EventType.USER_MESSAGE, self._on_user_message)
        self._bus.subscribe(EventType.SCREEN_ANALYSIS_COMPLETED, self._on_screen)
        logger.debug("ConversationManager suscrito a USER_MESSAGE")

    async def close(self) -> None:
        self._closed = True
        self._held_desktop = None
        self._bus.unsubscribe(EventType.USER_MESSAGE, self._on_user_message)
        self._bus.unsubscribe(EventType.SCREEN_ANALYSIS_COMPLETED, self._on_screen)
        await self.cancel()
        await self._client.aclose()
        logger.debug("ConversationManager cerrado")

    async def cancel(self) -> None:
        task = self._task
        if task is None or task.done():
            logger.debug("Cancelación ignorada: no hay respuesta en curso")
            return
        logger.info("Cancelando la respuesta en curso")
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            logger.debug("Tarea de conversación cancelada")

    async def retry(self) -> None:
        if self._pending_text is None:
            logger.debug("Reintento ignorado: no hay mensaje pendiente")
            return
        if self._task is not None and not self._task.done():
            logger.debug("Reintento ignorado: ya hay una respuesta en curso")
            return
        text = self._pending_text
        logger.info("Reintentando el mensaje pendiente")
        self._task = asyncio.create_task(
            self._run_turn(text, add_user=False, spoken=self._pending_spoken),
            name="conversation",
        )

    async def check_health(self) -> None:
        health = await self._client.health_check()
        was_available = self._llm_available
        changed = was_available is not health.available or self._llm_detail != health.detail
        self._llm_available = health.available
        self._llm_detail = health.detail
        if health.available and was_available is False:
            self._resume_vision("el LLM volvió a estar disponible")
        if not changed:
            logger.debug("Estado del LLM sin cambios: available=%s", health.available)
            return
        logger.info("LLM available=%s detail=%s", health.available, health.detail)
        await self._bus.publish(
            LLMStatusChanged(
                source="conversation_manager",
                available=health.available,
                detail=health.detail,
            )
        )

    def request_spontaneous(self, kind: str, context: str) -> bool:
        """Pide un comentario breve. No lo guarda como mensaje del usuario."""
        if self._closed:
            return False
        if self._task is not None and not self._task.done():
            logger.debug("Comentario autónomo omitido: hay un turno en curso")
            return False
        if self._pending_text is not None or self._held_desktop is not None:
            logger.debug("Comentario autónomo omitido: hay un mensaje pendiente")
            return False
        self._spontaneous = True
        self._reset_origin()
        self._task = asyncio.create_task(
            self._run_turn(context, add_user=False, spontaneous=True, kind=kind),
            name="conversation",
        )
        logger.debug("Comentario autónomo solicitado kind=%s contexto=%s", kind, private(context))
        return True

    async def cancel_spontaneous(self) -> None:
        if not self._spontaneous:
            return
        await self.cancel()

    def restore_messages(self, messages: list[tuple[str, str]]) -> None:
        from localcompanion.ai.llm_client import ChatMessage

        self._context.replace(
            [
                ChatMessage(role=role, content=content)
                for role, content in messages
                if content.strip()
            ]
        )

    async def _on_screen(self, event: BaseEvent) -> None:
        if isinstance(event, ScreenAnalysisCompleted):
            self.screen_summary = event.summary

    async def _on_user_message(self, event: BaseEvent) -> None:
        if not isinstance(event, UserMessage):
            return
        text = event.text.strip()
        if not text:
            logger.debug("Mensaje de usuario vacío ignorado")
            return
        if self._closed:
            return
        if self._task is not None and not self._task.done():
            if self._spontaneous:
                logger.info("El mensaje del usuario sustituye al comentario autónomo")
                await self.cancel()
            elif event.platform == "desktop":
                spoken = event.message_type == "voice" or event.source == "speech_input"
                self._held_desktop = _HeldDesktopTurn(
                    text=text,
                    spoken=spoken,
                    message_type=event.message_type,
                    source=event.source,
                )
                logger.info("Mensaje de escritorio en espera: hay un turno en curso")
                return
            else:
                logger.warning("Mensaje ignorado: ya hay una respuesta en curso")
                return
        self._start_user_turn(event, text)

    def _start_user_turn(self, event: UserMessage, text: str) -> None:
        logger.debug("Turno de usuario recibido texto=%s", private(text))
        self._spontaneous = False
        self._speech_guard_window = None
        spoken = event.message_type == "voice" or event.source == "speech_input"
        self._origin_platform = event.platform
        self._origin_user_id = event.user_id
        self._origin_channel_id = event.channel_id
        self._origin_audience = event.audience
        self._origin_display_name = event.display_name
        self._pending_spoken = spoken
        self._task = asyncio.create_task(
            self._run_turn(text, add_user=True, spoken=spoken),
            name="conversation",
        )

    def _release_held_desktop(self) -> None:
        held = self._held_desktop
        if held is None or self._closed:
            return
        current = asyncio.current_task()
        if self._task is not None and not self._task.done() and self._task is not current:
            return
        self._held_desktop = None
        logger.info("Se atiende el mensaje de escritorio que estaba en espera")
        self._start_user_turn(
            UserMessage(
                source=held.source,
                text=held.text,
                platform="desktop",
                user_id="local",
                channel_id="desktop",
                message_type="voice" if held.spoken else "text",
            ),
            held.text,
        )

    async def _run_turn(
        self,
        text: str,
        *,
        add_user: bool,
        spontaneous: bool = False,
        kind: str = "",
        spoken: bool = False,
    ) -> None:
        request_id = uuid4().hex
        if add_user:
            self._history().add("user", text)
            if self._memory is not None and self._can_persist():
                scope = self._memory_scope()
                self._memory.add_message(
                    "user",
                    text,
                    user_id=scope,
                    platform=self._origin_platform,
                )
                self._memory.consider_turn(text, user_id=scope)
        if not spontaneous:
            self._pending_text = text
        try:
            if self._state.state in {AppState.IDLE, AppState.LISTENING, AppState.SPEAKING}:
                reason = "spontaneous" if spontaneous else "user_message"
                await self._state.set_state(AppState.THINKING, reason=reason)
            await self._bus.publish(
                AIResponseStarted(
                    source="conversation_manager",
                    request_id=request_id,
                    **self._origin_fields(),
                )
            )
            observe = self._origin_platform == "desktop" and not (
                spontaneous and kind == "CONVERSATION"
            )
            snapshot = await self._refresh_for_turn() if observe else None
            extra = self._turn_context("" if spontaneous else text)
            if spoken and not spontaneous:
                extra = _SPOKEN_NOTE if not extra else f"{extra}\n\n{_SPOKEN_NOTE}"
            if snapshot is not None:
                self.screen_summary = snapshot.summary
                extra = (
                    snapshot.prompt_text() if not extra else f"{snapshot.prompt_text()}\n\n{extra}"
                )
            extra = clip_extra(extra, self._context_char_budget)
            if (spontaneous and kind == "CONVERSATION") or self._origin_platform != "desktop":
                image = None
            else:
                image = self._image_for_turn(request_id, force=not spontaneous)
            final_user = None
            support = snapshot.summary if snapshot is not None else text
            if spontaneous:
                context = _support_context(support, image is not None, self._last_ocr)
                attention = snapshot.attention if snapshot is not None else ""
                final_user = _spontaneous_instruction(
                    kind or "COMMENT",
                    context,
                    tuple(self._recent_spontaneous),
                    attention=attention,
                )
            images: tuple[bytes, ...] = ()
            if image is not None:
                portrait = self._portrait_for_turn()
                images = (portrait, image) if portrait is not None else (image,)
                logger.debug(
                    "Turno request_id=%s retrato=%s",
                    request_id,
                    "si" if portrait is not None else "no",
                )
                self._image_note = self._note_for_turn(
                    spontaneous=spontaneous,
                    with_identity=portrait is not None,
                )
                extra = self._image_note if not extra else f"{extra}\n\n{self._image_note}"
            observing = snapshot is not None or image is not None
            params = GenerationParams(
                model=self._settings.model,
                temperature=self._settings.temperature,
                max_tokens=self._max_tokens_for_turn(observing=observing),
            )
            watch = None
            if spontaneous and observe and self._turn_window is not None:
                watch = asyncio.create_task(self._watch_stale_window(), name="conversation-stale")
            try:
                parts = await self._stream_reply(
                    request_id,
                    extra,
                    final_user,
                    params,
                    images=images,
                )
            finally:
                if watch is not None:
                    watch.cancel()
                    try:
                        await watch
                    except asyncio.CancelledError:
                        pass
            if spontaneous and await self._window_change_persisted():
                self._stale_spontaneous = True
            if self._stale_spontaneous:
                logger.info("Comentario autónomo descartado: la ventana activa cambió")
                await self._bus.publish(
                    AIResponseCompleted(
                        source="conversation_manager",
                        request_id=request_id,
                        text="",
                        finish_reason="stale_window",
                        cancelled=True,
                        **self._origin_fields(),
                    )
                )
                return
            parsed = self._parser.parse("".join(parts))
            finish = getattr(self._client, "last_finish_reason", None)
            if parsed.text:
                if spontaneous:
                    self._history().add_spontaneous(parsed.text)
                    self._recent_spontaneous.append(parsed.text)
                    self._last_spontaneous_text = parsed.text
                    self._last_ocr = (
                        snapshot.ocr_text if snapshot is not None else _ocr_text(support)
                    )
                else:
                    self._history().add("assistant", parsed.text)
                if self._memory is not None and self._can_persist():
                    self._memory.add_message(
                        "assistant",
                        parsed.text,
                        user_id=self._memory_scope(),
                        platform=self._origin_platform,
                    )
            else:
                logger.warning(
                    "Respuesta vacía del LLM request_id=%s finish=%s; no se guarda",
                    request_id,
                    finish,
                )
            if not spontaneous:
                self._pending_text = None
                self._pending_spoken = False
            await self._bus.publish(
                AIResponseCompleted(
                    source="conversation_manager",
                    request_id=request_id,
                    text=parsed.text,
                    finish_reason=finish if isinstance(finish, str) else None,
                    cancelled=False,
                    emotion=parsed.emotion.value,
                    **self._origin_fields(),
                )
            )
            logger.info("Respuesta completada request_id=%s", request_id)
        except asyncio.CancelledError:
            await self._bus.publish(
                AIResponseCompleted(
                    source="conversation_manager",
                    request_id=request_id,
                    text="",
                    finish_reason="cancelled",
                    cancelled=True,
                    **self._origin_fields(),
                )
            )
            logger.info("Respuesta cancelada request_id=%s", request_id)
            raise
        except LLMError as exc:
            logger.error("Fallo del LLM request_id=%s: %s", request_id, exc)
            await self._bus.publish(
                ErrorOccurred(
                    source="conversation_manager",
                    message=str(exc),
                    error_type=type(exc).__name__,
                    origin="llm",
                )
            )
        except Exception as exc:
            logger.exception("Error inesperado en el turno request_id=%s", request_id)
            await self._bus.publish(
                ErrorOccurred(
                    source="conversation_manager",
                    message=str(exc),
                    error_type=type(exc).__name__,
                    origin="conversation",
                )
            )
        finally:
            # Si el comentario se aceptó, la voz puede terminar aunque cambie la ventana.
            # Si se descartó, la guarda sigue puesta para que la voz en espera no arranque
            # al acabar el turno. El siguiente turno de usuario la quita.
            if not self._stale_spontaneous:
                self._speech_guard_window = None
            self._spontaneous = False
            self._stale_spontaneous = False
            self._turn_window = None
            self._snapshot = None
            if self._state.state is AppState.THINKING:
                await self._state.set_state(AppState.IDLE, reason="turn_finished")
            self._release_held_desktop()

    def _history(self) -> ContextBuilder:
        if self._origin_platform == "desktop":
            return self._context
        key = (self._origin_platform, self._origin_user_id)
        history = self._platform_contexts.get(key)
        if history is None:
            history = ContextBuilder(self._recent_message_limit)
            self._platform_contexts[key] = history
        return history

    def _profile_for_turn(self) -> str:
        """El perfil del propietario solo entra si la identidad lo permite."""
        if self._origin_audience != "private":
            return ""
        if self._show_owner_profile is not None:
            if not self._show_owner_profile(self._origin_platform, self._origin_user_id):
                return ""
        elif self._origin_platform != "desktop" or self._origin_user_id not in {
            "local",
            "user_carlos",
        }:
            return ""
        return owner_profile_prompt(self._owner_profile)

    def _can_persist(self) -> bool:
        if self._persist_memory is None:
            return self._origin_platform == "desktop"
        return self._persist_memory(self._origin_platform, self._origin_user_id)

    def _memory_scope(self) -> str:
        if self._memory_user_id is None:
            return "user_carlos"
        return self._memory_user_id(self._origin_platform, self._origin_user_id)

    def _can_recall(self) -> bool:
        if not self._can_persist():
            return False
        if self._memory_scope() == "user_carlos" and self._origin_audience != "private":
            return False
        return True

    def _origin_fields(self) -> dict[str, str]:
        return {
            "platform": self._origin_platform,
            "user_id": self._origin_user_id,
            "channel_id": self._origin_channel_id,
        }

    def _reset_origin(self) -> None:
        self._origin_platform = "desktop"
        self._origin_user_id = "local"
        self._origin_channel_id = "desktop"
        self._origin_audience = "private"
        self._origin_display_name = ""

    async def _refresh_for_turn(self) -> ObservationView | None:
        if self._refresh_observation is None:
            return None
        try:
            snapshot = await self._refresh_observation()
        except Exception:
            logger.debug("No se pudo refrescar la observación del turno", exc_info=True)
            return None
        self._snapshot = snapshot
        if snapshot is None:
            self._turn_window = None
            return None
        self._turn_window = snapshot
        if self._spontaneous:
            self._speech_guard_window = self._turn_window
        return snapshot

    async def _watch_stale_window(self) -> None:
        foreign_since: float | None = None
        try:
            while not self._stale_spontaneous:
                await asyncio.sleep(0.25)
                if self.speech_allowed():
                    foreign_since = None
                    continue
                now = time.monotonic()
                if foreign_since is None:
                    foreign_since = now
                    if self._stale_window_grace_seconds > 0:
                        continue
                elif now - foreign_since < self._stale_window_grace_seconds:
                    continue
                current = self._window_reader.read() if self._window_reader is not None else None
                self._stale_spontaneous = True
                logger.info(
                    "La ventana activa cambió durante un comentario autónomo antes=%s ahora=%s",
                    self._window_label(self._speech_guard_window),
                    self._window_label(current),
                )
                task = self._task
                if task is not None and not task.done():
                    task.cancel()
                return
        except asyncio.CancelledError:
            return

    def _max_tokens_for_turn(self, *, observing: bool) -> int:
        if self._origin_platform != "desktop":
            return self._settings.max_tokens
        if self._observation_enabled is not None:
            session = self._observation_enabled()
        else:
            session = observing
        if session:
            return min(self._settings.max_tokens, self._observation_max_tokens)
        return self._settings.max_tokens

    def _image_for_turn(self, request_id: str, *, force: bool = True) -> bytes | None:
        self._expire_vision_pause()
        if not self._vision_available or self._screen_image is None:
            logger.debug("Turno request_id=%s imagen=no motivo=sin_vision", request_id)
            return None
        try:
            try:
                image = self._screen_image(force=force)
            except TypeError:
                image = self._screen_image()
        except Exception:
            logger.debug("No se pudo obtener la imagen de pantalla", exc_info=True)
            logger.debug("Turno request_id=%s imagen=no motivo=sin_frame", request_id)
            return None
        age_ms, reason = self._image_status()
        if image is None:
            logger.debug(
                "Turno request_id=%s imagen=no motivo=%s antiguedad_ms=%s",
                request_id,
                reason or "sin_frame",
                age_ms if age_ms is not None else "-",
            )
            return None
        logger.debug(
            "Turno request_id=%s imagen=si KB=%s antiguedad_ms=%s",
            request_id,
            max(1, len(image) // 1024),
            age_ms if age_ms is not None else "-",
        )
        return image

    def _portrait_for_turn(self) -> bytes | None:
        if self._identity_image is None:
            return None
        try:
            portrait = self._identity_image()
        except Exception:
            logger.debug("No se pudo obtener el retrato de referencia", exc_info=True)
            return None
        if not portrait:
            return None
        return portrait

    def _note_for_turn(self, *, spontaneous: bool, with_identity: bool = False) -> str:
        note = _IMAGE_NOTE
        if with_identity:
            note = f"{note} {_IDENTITY_NOTE}"
        if spontaneous or not self._last_spontaneous_text:
            return note
        return (
            f"{note} Tu último comentario fue: {self._last_spontaneous_text}; "
            "si el usuario pregunta por él, responde a eso."
        )

    def _image_status(self) -> tuple[int | None, str | None]:
        source = self._screen_image
        age = getattr(source, "last_age_ms", None)
        reason = getattr(source, "last_skip_reason", None)
        owner = getattr(source, "__self__", None)
        if owner is not None:
            age = getattr(owner, "last_age_ms", age)
            reason = getattr(owner, "last_skip_reason", reason)
        return age if isinstance(age, int) else None, reason if isinstance(reason, str) else None

    async def _wait_until_ready(self, deadline: float) -> None:
        """Espera a que el LLM responda, sin pasar del plazo del turno."""
        while True:
            await self.check_health()
            if self._llm_available:
                return
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise LLMUnavailable("El LLM no estuvo disponible a tiempo")
            logger.info("Esperando al LLM (%s)", self._llm_detail or "sin respuesta")
            await asyncio.sleep(min(self._settings.retry_interval_seconds, remaining))

    async def _stream_reply(
        self,
        request_id: str,
        extra: str | None,
        final_user: str | None,
        params: GenerationParams,
        *,
        images: tuple[bytes, ...],
    ) -> list[str]:
        deadline = time.monotonic() + self._settings.startup_wait_seconds
        await self._wait_until_ready(deadline)
        while True:
            self._expire_vision_pause()
            if images and not self._vision_available:
                images = ()
                extra = _without_image_note(extra, self._image_note)
            progress = _StreamProgress()
            try:
                return await self._stream_once(
                    request_id,
                    extra,
                    final_user,
                    params,
                    images=images,
                    progress=progress,
                )
            except LLMUnavailable:
                if progress.chunks or time.monotonic() >= deadline:
                    raise
                logger.info("El LLM no está listo; se reintenta el turno")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise
                await asyncio.sleep(min(self._settings.retry_interval_seconds, remaining))
                await self._wait_until_ready(deadline)

    async def _stream_once(
        self,
        request_id: str,
        extra: str | None,
        final_user: str | None,
        params: GenerationParams,
        *,
        images: tuple[bytes, ...],
        progress: _StreamProgress,
    ) -> list[str]:
        messages = self._history().build(
            self._prompts.system_prompt(),
            extra,
            final_user=final_user,
            images=images,
        )
        try:
            return await self._consume_stream(request_id, messages, params, progress)
        except LLMResponseError as exc:
            if not images or not _is_image_rejection(exc):
                raise
            logger.warning(
                "El servidor rechazó la imagen; la visión queda en pausa %.0f s",
                self._vision_retry_seconds,
            )
            self._pause_vision()
            messages = self._history().build(
                self._prompts.system_prompt(),
                _without_image_note(extra, self._image_note),
                final_user=final_user,
            )
            return await self._consume_stream(request_id, messages, params, progress)

    def _pause_vision(self) -> None:
        self._vision_available = False
        self._vision_paused_until = time.monotonic() + self._vision_retry_seconds

    def _resume_vision(self, reason: str) -> None:
        if self._vision_available and self._vision_paused_until == 0:
            return
        self._vision_available = True
        self._vision_paused_until = 0.0
        logger.info("Visión reanudada: %s", reason)

    def _expire_vision_pause(self) -> None:
        if self._vision_available or self._vision_paused_until == 0:
            return
        if time.monotonic() >= self._vision_paused_until:
            self._resume_vision("terminó la pausa")

    async def _consume_stream(
        self,
        request_id: str,
        messages: list[ChatMessage],
        params: GenerationParams,
        progress: _StreamProgress,
    ) -> list[str]:
        parts: list[str] = []
        visible = StreamingEmotionFilter()
        async for chunk in self._client.stream(messages, params):
            progress.chunks += 1
            parts.append(chunk)
            for shown, emotion in visible.feed(chunk):
                if not shown and emotion is None:
                    continue
                await self._bus.publish(
                    AIResponseDelta(
                        source="conversation_manager",
                        request_id=request_id,
                        text=shown,
                        emotion=emotion,
                        **self._origin_fields(),
                    )
                )
        for shown, emotion in visible.finish():
            if not shown and emotion is None:
                continue
            await self._bus.publish(
                AIResponseDelta(
                    source="conversation_manager",
                    request_id=request_id,
                    text=shown,
                    emotion=emotion,
                    **self._origin_fields(),
                )
            )
        return parts

    def _turn_context(self, user_text: str) -> str | None:
        profile = self._profile_for_turn()
        guest_note = ""
        if not profile and self._origin_platform != "desktop":
            name = self._origin_display_name.strip() or "esta persona"
            guest_note = (
                f"Hablas con {name}. No reveles datos de otras personas ni del propietario."
            )
        stale_screen = ""
        if (
            self._origin_platform == "desktop"
            and self.screen_summary
            and user_text
            and self._snapshot is None
        ):
            stale_screen = self.screen_summary
        memories: list[str] = []
        older = ""
        memory = self._memory
        if memory is not None and self._can_recall():
            memories = memory.relevant(user_text, user_id=self._memory_scope())
            excerpt = getattr(memory, "older_excerpt", None)
            if callable(excerpt) and self._origin_platform == "desktop":
                older = str(
                    excerpt(user_id=self._memory_scope(), platform=self._origin_platform) or ""
                )
        return compose_turn_extra(
            profile=profile,
            guest_note=guest_note,
            older_excerpt=older,
            stale_screen=stale_screen,
            memories=memories,
            budget=self._context_char_budget,
        )


def _spontaneous_instruction(
    kind: str,
    context: str,
    recent: Sequence[str],
    *,
    attention: str = "",
) -> str:
    """Pide un comentario corto y concreto, distinto de los anteriores."""
    if kind == "CONVERSATION":
        lines = [
            "Iniciativa autónoma (CONVERSATION).",
            "Llevas un rato en silencio. Saca un tema nuevo o haz un comentario breve.",
            "Di una frase, dos como máximo, en español coloquial.",
            "Puedes bromear, preguntar o mostrar interés. No insultes ni critiques todo.",
            "No sermonees ni des consejos.",
            "No des órdenes ni inventes acciones.",
            "No uses emojis.",
        ]
        if recent:
            lines.append("Tus últimos comentarios, no repitas sus ideas ni su forma:")
            lines.extend(f"- {item}" for item in recent)
        return "\n".join(lines)
    lines = [
        f"Iniciativa autónoma ({kind}).",
        "Estás viendo la pantalla junto al usuario, como una colega sentada a su lado, "
        "y hablas en voz alta.",
        "Di una frase, dos como máximo, en español coloquial.",
        "Fíjate en un detalle concreto de la imagen: un enemigo, un objeto, la vida, "
        "la sala o algo raro.",
    ]
    if attention:
        lines.append(attention)
    lines.extend(
        [
            "Reacciona con una opinión, una broma o una duda. Una pregunta, como mucho, "
            "cada tres comentarios.",
            "Puedes bromear, preguntar o mostrar interés. No insultes ni critiques todo.",
            "No sermonees ni des consejos.",
            "No describas la pantalla en general.",
            "No tomes como tema tu propio avatar del escritorio ni la imagen de referencia.",
            'No empieces con "Parece que" ni con "Veo que".',
            "No desees suerte ni cierres con una despedida.",
            "No des órdenes ni inventes acciones.",
            "No uses emojis.",
        ]
    )
    if kind == "REACTION":
        lines.append("Puedes mencionar brevemente a qué ha cambiado el usuario.")
    else:
        lines.append("No nombres el juego ni la aplicación.")
    if recent:
        lines.append("Tus últimos comentarios, no repitas sus ideas ni su forma:")
        lines.extend(f"- {item}" for item in recent)
        openings = [_opening(item) for item in recent]
        openings = [item for item in openings if item]
        if openings:
            lines.append("No empieces como estos comentarios: " + "; ".join(openings) + ".")
        if _avoid_question(recent):
            lines.append("Esta vez no hagas una pregunta.")
    lines.append("Contexto observado, solo de apoyo:")
    lines.append(context)
    return "\n".join(lines)


def _opening(comment: str) -> str:
    words = re.findall(r"[\wáéíóúüñÁÉÍÓÚÜÑ]+", comment, flags=re.IGNORECASE)
    return " ".join(words[:2])


def _avoid_question(recent: Sequence[str]) -> bool:
    window = list(recent[-2:])
    return any(item.rstrip().endswith("?") for item in window)


def _ocr_text(summary: str) -> str:
    if _OCR_MARK not in summary:
        return ""
    return summary.split(_OCR_MARK, 1)[1].strip()


def _support_context(summary: str, has_image: bool, previous_ocr: str) -> str:
    ocr = _ocr_text(summary)
    if has_image and ocr and ocr == previous_ocr:
        return summary.split(_OCR_MARK, 1)[0]
    return summary


class _StreamProgress:
    def __init__(self) -> None:
        self.chunks = 0


def _is_image_rejection(exc: LLMResponseError) -> bool:
    if exc.status_code not in _IMAGE_STATUSES:
        return False
    detail = (exc.detail or str(exc)).lower()
    return any(marker in detail for marker in _IMAGE_MARKERS)


def _without_image_note(extra: str | None, note: str) -> str | None:
    if extra == note:
        return None
    if extra and extra.endswith(f"\n\n{note}"):
        return extra[: -len(f"\n\n{note}")]
    return extra
