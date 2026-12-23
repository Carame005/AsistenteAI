"""Bot de texto de Discord. Si falta el token, no se conecta."""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Callable

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import (
    AIResponseCompleted,
    BaseEvent,
    ErrorOccurred,
    EventType,
    UserMessage,
)
from localcompanion.core.logging_setup import private
from localcompanion.integrations.discord_policy import (
    IncomingDiscordMessage,
    clean_mention,
    consent_command,
    ignore_reason,
    load_access,
    split_discord_text,
)
from localcompanion.memory.memory_manager import MemoryManager
from localcompanion.users.identity import IdentityStore
from localcompanion.users.secrets import bot_token

logger = logging.getLogger("localcompanion.discord")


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
        memory: MemoryManager | None = None,
    ) -> None:
        self._bus = bus
        self._identity = identity
        self._enabled = enabled
        self._is_paused = is_paused or (lambda: False)
        self._is_busy = is_busy or (lambda: False)
        self._memory = memory
        self._noticed: set[str] = set()
        self._client = None
        self._task: asyncio.Task[None] | None = None
        self._channels: dict[str, object] = {}
        self._queue: deque[UserMessage] = deque()
        self._closed = False
        self._subscribed = False
        self._lock = asyncio.Lock()

    @property
    def enabled(self) -> bool:
        return self._enabled

    def start(self) -> None:
        if not self._subscribed:
            self._bus.subscribe(EventType.AI_RESPONSE_COMPLETED, self._on_completed)
            self._bus.subscribe(EventType.ERROR_OCCURRED, self._on_error)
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
                await self._stop_client()
                logger.info("Discord apagado desde la ventana")
                return
            logger.info("Discord encendido desde la ventana")
            self._connect()

    async def close(self) -> None:
        self._closed = True
        self._enabled = False
        self._queue.clear()
        if self._subscribed:
            self._bus.unsubscribe(EventType.AI_RESPONSE_COMPLETED, self._on_completed)
            self._bus.unsubscribe(EventType.ERROR_OCCURRED, self._on_error)
            self._subscribed = False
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
        access = load_access()
        logger.info(
            "Discord arranca canales=%s dm_propietario=%s",
            len(access.channel_ids),
            access.allow_owner_dm,
        )
        if not access.channel_ids:
            logger.warning(
                "Discord no tiene canales autorizados; en un servidor no responderá"
            )
        self._task = asyncio.create_task(self._run(), name="discord-text")

    async def _stop_client(self) -> None:
        client = self._client
        if client is not None and not client.is_closed():
            await client.close()
        task = self._task
        if task is not None:
            try:
                await asyncio.wait_for(task, timeout=10)
            except TimeoutError:
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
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
        intents = discord.Intents.default()
        intents.message_content = True
        client = discord.Client(intents=intents)
        self._client = client

        @client.event
        async def on_ready() -> None:
            user = client.user
            logger.info(
                "Bot de Discord conectado bot_id=%s servidores=%s",
                getattr(user, "id", ""),
                len(client.guilds),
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

        try:
            await client.start(token)
        except asyncio.CancelledError:
            raise
        except discord.errors.PrivilegedIntentsRequired:
            logger.error(
                "Discord rechazó la conexión: activa Message Content Intent "
                "en el portal del bot. El escritorio sigue."
            )
        except Exception:
            logger.exception("No se pudo conectar el bot de Discord; el escritorio sigue")
        finally:
            if not client.is_closed():
                await client.close()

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
        text = clean_mention(incoming.content, incoming.bot_user_id)
        if not text:
            logger.debug("Discord ignora motivo=empty_mention canal=%s", incoming.channel_id)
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
        self._queue.append(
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
        if (
            isinstance(event, AIResponseCompleted)
            and event.platform == "discord"
            and self._enabled
        ):
            await self._reply(event)
        await self._flush()

    async def _on_error(self, event: BaseEvent) -> None:
        if isinstance(event, ErrorOccurred):
            await self._flush()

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
