"""Bot de texto de Discord. Si falta el token, no se conecta."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict, deque
from collections.abc import Callable
from typing import Protocol

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import (
    AIResponseCompleted,
    BaseEvent,
    ErrorOccurred,
    EventType,
    StateChanged,
    UserMessage,
)
from localcompanion.core.logging_setup import private
from localcompanion.integrations.discord_policy import (
    IncomingDiscordMessage,
    clean_mention,
    clip_incoming_text,
    consent_command,
    ignore_reason,
    load_access,
    split_discord_text,
)
from localcompanion.users.identity import IdentityStore
from localcompanion.users.secrets import bot_token

logger = logging.getLogger("localcompanion.discord")

QUEUE_LIMIT = 8
_RECONNECT_CAP_SECONDS = 30.0


class DiscordMemory(Protocol):
    """Memoria que el bot usa para consentimiento. No abre la conversación."""

    def save_profile(self, user_id: str, display_name: str) -> None: ...

    def set_consent(self, user_id: str, granted: bool) -> None: ...

    def has_consent(self, user_id: str) -> bool: ...

    def forget_user(self, user_id: str) -> None: ...


class DiscordTextBot:
    """Recibe menciones y responde en el mismo canal. No usa la voz del escritorio."""

    def __init__(
        self,
        bus: EventBus,
        identity: IdentityStore,
        *,
        enabled: bool = True,
        is_paused: Callable[[], bool] | None = None,
        is_busy: Callable[[], bool] | None = None,
        memory: DiscordMemory | None = None,
        incoming_text_limit: int = 1500,
        rate_limit_count: int = 5,
        rate_limit_window_seconds: float = 60.0,
    ) -> None:
        self._bus = bus
        self._identity = identity
        self._enabled = enabled
        self._is_paused = is_paused or (lambda: False)
        self._is_busy = is_busy or (lambda: False)
        self._memory = memory
        self._incoming_text_limit = incoming_text_limit
        self._rate_limit_count = rate_limit_count
        self._rate_limit_window_seconds = rate_limit_window_seconds
        self._rate_hits: dict[str, deque[float]] = defaultdict(deque)
        self._noticed: set[str] = set()
        self._client = None
        self._task: asyncio.Task[None] | None = None
        self._channels: dict[str, object] = {}
        self._queue: deque[UserMessage] = deque()
        self._replies: deque[AIResponseCompleted] = deque()
        self._reply_task: asyncio.Task[None] | None = None
        self._closed = False
        self._subscribed = False
        self._lock = asyncio.Lock()
        self._wake = asyncio.Event()

    @property
    def enabled(self) -> bool:
        return self._enabled

    def start(self) -> None:
        if not self._subscribed:
            self._bus.subscribe(EventType.AI_RESPONSE_COMPLETED, self._on_completed)
            self._bus.subscribe(EventType.ERROR_OCCURRED, self._on_error)
            self._bus.subscribe(EventType.STATE_CHANGED, self._on_state)
            self._subscribed = True
        if not self._enabled:
            logger.info("Discord desactivado")
            return
        self._connect()

    async def set_enabled(self, enabled: bool) -> None:
        """Enciende o apaga el bot sin cerrar la aplicación."""
        async with self._lock:
            if self._closed:
                return
            self._enabled = enabled
            if not enabled:
                self._queue.clear()
                self._replies.clear()
                self._wake.set()
                await self._stop_replies()
                await self._stop_client()
                logger.info("Discord apagado desde la ventana")
                return
            logger.info("Discord encendido desde la ventana")
            self._connect()

    async def close(self) -> None:
        self._closed = True
        self._enabled = False
        self._queue.clear()
        self._replies.clear()
        self._wake.set()
        if self._subscribed:
            self._bus.unsubscribe(EventType.AI_RESPONSE_COMPLETED, self._on_completed)
            self._bus.unsubscribe(EventType.ERROR_OCCURRED, self._on_error)
            self._bus.unsubscribe(EventType.STATE_CHANGED, self._on_state)
            self._subscribed = False
        await self._stop_replies()
        await self._stop_client()
        logger.info("Bot de Discord cerrado")

    def _connect(self) -> None:
        if self._closed or not self._enabled:
            return
        if self._task is not None and not self._task.done():
            return
        if not bot_token():
            logger.info("Discord en espera: falta el token del bot")
            return
        self._wake.clear()
        access = load_access()
        logger.info(
            "Discord arranca canales=%s dm_propietario=%s",
            len(access.channel_ids),
            access.allow_owner_dm,
        )
        if not access.channel_ids:
            logger.warning("Discord no tiene canales autorizados; en un servidor no responderá")
        self._task = asyncio.create_task(self._run(), name="discord-text")

    async def _stop_client(self) -> None:
        self._wake.set()
        client = self._client
        task = self._task
        had_connection = client is not None or task is not None
        if client is not None and not client.is_closed():
            await client.close()
        if task is not None:
            try:
                await asyncio.wait_for(task, timeout=2)
            except TimeoutError:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
            except asyncio.CancelledError:
                if not task.done():
                    raise
        if had_connection:
            # aiohttp cierra el conector en el siguiente ciclo del bucle.
            await asyncio.sleep(0.25)
        self._task = None
        self._client = None

    async def _run(self) -> None:
        token = bot_token()
        if not token:
            return
        try:
            import discord
        except ImportError:
            logger.exception("discord.py no está instalado; el chat de escritorio sigue")
            return
        attempt = 0
        while not self._closed and self._enabled:
            intents = discord.Intents.default()
            intents.message_content = True
            client = discord.Client(intents=intents)
            self._client = client

            @client.event
            async def on_ready(bound: object = client) -> None:
                user = getattr(bound, "user", None)
                guilds = getattr(bound, "guilds", [])
                logger.info(
                    "Bot de Discord conectado bot_id=%s servidores=%s",
                    getattr(user, "id", ""),
                    len(guilds),
                )

            @client.event
            async def on_disconnect() -> None:
                logger.warning("Bot de Discord desconectado")

            @client.event
            async def on_resumed() -> None:
                logger.info("Bot de Discord reconectado")

            @client.event
            async def on_message(message: object) -> None:
                await self._handle_message(message)

            retry = False
            try:
                await client.start(token)
            except asyncio.CancelledError:
                raise
            except discord.errors.PrivilegedIntentsRequired:
                logger.error(
                    "Discord rechazó la conexión: activa Message Content Intent "
                    "en el portal del bot. El escritorio sigue."
                )
                return
            except Exception:
                logger.exception("No se pudo conectar el bot de Discord; el escritorio sigue")
                retry = True
            finally:
                if not client.is_closed():
                    await client.close()
            if not retry or self._closed or not self._enabled:
                return
            attempt += 1
            delay = min(_RECONNECT_CAP_SECONDS, float(2 ** min(attempt, 5)))
            logger.info("Discord reintenta la conexión en %.0f s", delay)
            try:
                await asyncio.wait_for(self._wake.wait(), timeout=delay)
            except TimeoutError:
                continue
            return

    async def _handle_message(self, message: object) -> None:
        if self._closed or not self._enabled or self._client is None:
            return
        author = getattr(message, "author", None)
        channel = getattr(message, "channel", None)
        bot_user = getattr(self._client, "user", None)
        if author is None or channel is None or bot_user is None:
            return
        guild = getattr(message, "guild", None)
        parent_id = getattr(channel, "parent_id", None)
        mentions = getattr(message, "mentions", []) or []
        incoming = IncomingDiscordMessage(
            author_id=str(getattr(author, "id", "")),
            author_is_bot=bool(getattr(author, "bot", False)),
            channel_id=str(getattr(channel, "id", "")),
            parent_channel_id="" if parent_id is None else str(parent_id),
            is_dm=guild is None,
            mentions_bot=any(getattr(item, "id", None) == bot_user.id for item in mentions),
            content=str(getattr(message, "content", "") or ""),
            bot_user_id=str(bot_user.id),
        )
        owner_id = self._identity.owner().platform_accounts.get("discord", "")
        reason = ignore_reason(
            incoming,
            load_access(),
            owner_discord_id=owner_id,
            paused=self._is_paused(),
        )
        if reason:
            log = logger.info if incoming.mentions_bot or incoming.is_dm else logger.debug
            log(
                "Discord ignora motivo=%s canal=%s autor=%s dm=%s texto=%s",
                reason,
                incoming.channel_id,
                incoming.author_id,
                incoming.is_dm,
                private(incoming.content),
            )
            return
        text = clip_incoming_text(
            clean_mention(incoming.content, incoming.bot_user_id),
            self._incoming_text_limit,
        )
        if not text:
            logger.debug("Discord ignora motivo=empty_mention canal=%s", incoming.channel_id)
            return
        if self._rate_limited(incoming.author_id):
            logger.info(
                "Discord ignora motivo=rate_limit canal=%s autor=%s",
                incoming.channel_id,
                incoming.author_id,
            )
            return
        logger.info(
            "Discord acepta canal=%s autor=%s dm=%s texto=%s",
            incoming.channel_id,
            incoming.author_id,
            incoming.is_dm,
            private(text),
        )
        display_name = str(getattr(author, "display_name", "") or getattr(author, "name", "") or "")
        user = self._identity.remember_discord_name(incoming.author_id, display_name)
        self._channels[incoming.channel_id] = channel
        command = consent_command(text)
        if command:
            logger.info(
                "Discord orden de memoria comando=%s autor=%s",
                command,
                incoming.author_id,
            )
            await self._handle_consent(channel, user.internal_id, incoming.author_id, command, user)
            return
        self._enqueue(
            UserMessage(
                source="discord",
                text=text,
                platform="discord",
                user_id=incoming.author_id,
                channel_id=incoming.channel_id,
                message_type="text",
                audience="private" if incoming.is_dm else "public",
                display_name=display_name,
            )
        )
        await self._flush()

    async def _handle_consent(
        self,
        channel: object,
        internal_id: str,
        discord_id: str,
        command: str,
        user: object,
    ) -> None:
        send = getattr(channel, "send", None)
        if send is None:
            return
        if self._memory is None:
            await send("Ahora mismo no puedo guardar memoria.")
            return
        role = getattr(user, "role", "")
        if role == "owner":
            await send("Tu memoria ya está activa en este equipo.")
            return
        if command == "accept":
            saved = self._identity.accept_discord_memory(
                discord_id,
                str(getattr(user, "display_name", "")),
            )
            self._memory.save_profile(saved.internal_id, saved.display_name)
            self._memory.set_consent(saved.internal_id, True)
            await send("De acuerdo. Guardaré solo lo tuyo, y no lo mezclaré con otras personas.")
            return
        if command == "decline":
            if not getattr(user, "temporary", True):
                self._memory.set_consent(internal_id, False)
            await send("De acuerdo. No guardaré memoria tuya.")
            return
        if not getattr(user, "temporary", True):
            self._memory.forget_user(internal_id)
        await send("He borrado la memoria que tenía de ti.")

    async def _on_completed(self, event: BaseEvent) -> None:
        if isinstance(event, AIResponseCompleted) and event.platform == "discord" and self._enabled:
            self._replies.append(event)
            self._ensure_reply_worker()
        self._schedule_flush()

    async def _on_error(self, event: BaseEvent) -> None:
        if isinstance(event, ErrorOccurred):
            self._schedule_flush()

    async def _on_state(self, event: BaseEvent) -> None:
        if isinstance(event, StateChanged) and event.current == "IDLE":
            self._schedule_flush()

    def _enqueue(self, message: UserMessage) -> None:
        for index, item in enumerate(self._queue):
            if item.user_id == message.user_id:
                del self._queue[index]
                logger.info(
                    "Discord descarta el mensaje anterior del mismo autor autor=%s",
                    message.user_id,
                )
                break
        self._queue.append(message)
        while len(self._queue) > QUEUE_LIMIT:
            dropped = self._queue.popleft()
            logger.info(
                "Discord descarta mensaje por cola llena autor=%s canal=%s",
                dropped.user_id,
                dropped.channel_id,
            )

    def _schedule_flush(self) -> None:
        asyncio.create_task(self._flush(), name="discord-flush")

    def _ensure_reply_worker(self) -> None:
        if self._reply_task is not None and not self._reply_task.done():
            return
        self._reply_task = asyncio.create_task(self._reply_loop(), name="discord-reply")

    async def _stop_replies(self) -> None:
        task = self._reply_task
        self._reply_task = None
        if task is None:
            return
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass

    async def _reply_loop(self) -> None:
        try:
            while self._replies and not self._closed and self._enabled:
                event = self._replies.popleft()
                await self._reply(event)
        except asyncio.CancelledError:
            logger.debug("Envío de respuestas de Discord cancelado")
            raise
        finally:
            if not self._closed:
                self._schedule_flush()

    async def _flush(self) -> None:
        if self._closed or not self._enabled or not self._queue:
            return
        if self._is_busy():
            logger.debug("Discord en cola pendientes=%s", len(self._queue))
            return
        message = self._queue.popleft()
        logger.info(
            "Discord entrega turno canal=%s autor=%s pendientes=%s",
            message.channel_id,
            message.user_id,
            len(self._queue),
        )
        await self._bus.publish(message)

    def _rate_limited(self, user_id: str) -> bool:
        now = time.monotonic()
        hits = self._rate_hits[user_id]
        window = self._rate_limit_window_seconds
        while hits and now - hits[0] > window:
            hits.popleft()
        if len(hits) >= self._rate_limit_count:
            return True
        hits.append(now)
        return False

    async def _reply(self, event: AIResponseCompleted) -> None:
        if event.cancelled or not event.text.strip():
            logger.info(
                "Discord no responde canal=%s cancelada=%s",
                event.channel_id,
                event.cancelled,
            )
            return
        channel = self._channels.get(event.channel_id)
        send = getattr(channel, "send", None)
        if send is None:
            logger.warning("No hay canal de Discord para responder")
            return
        text = event.text
        user = self._identity.resolve("discord", event.user_id)
        if (
            user.role != "owner"
            and event.user_id not in self._noticed
            and (
                user.temporary
                or self._memory is None
                or not self._memory.has_consent(user.internal_id)
            )
        ):
            self._noticed.add(event.user_id)
            text = (
                f"{text}\n\nSi quieres que recuerde cosas tuyas, escribe: acepto memoria. "
                "Para borrarlo después: borra mi memoria."
            )
        chunks = split_discord_text(text)
        for chunk in chunks:
            try:
                await send(chunk)
            except Exception:
                logger.exception("No se pudo enviar la respuesta a Discord")
                return
        logger.info(
            "Discord responde canal=%s partes=%s texto=%s",
            event.channel_id,
            len(chunks),
            private(text),
        )
