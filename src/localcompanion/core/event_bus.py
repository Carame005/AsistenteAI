"""EventBus asíncrono en proceso."""

from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from collections.abc import Awaitable, Callable

from localcompanion.core.events import BaseEvent, ErrorOccurred, EventType

logger = logging.getLogger(__name__)
trace = logging.getLogger(f"{__name__}.trace")
SLOW_HANDLER_MS = 250

EventHandler = Callable[[BaseEvent], Awaitable[None]]

DEFAULT_QUEUE_SIZE = 256
DEFAULT_CLOSE_TIMEOUT = 5.0


class EventBus:
    """Bus de eventos con cola acotada y aislamiento de errores por handler."""

    def __init__(self, maxsize: int = DEFAULT_QUEUE_SIZE) -> None:
        self._handlers: dict[EventType, list[EventHandler]] = defaultdict(list)
        self._queue: asyncio.Queue[BaseEvent] = asyncio.Queue(maxsize=maxsize)
        self._dispatcher: asyncio.Task[None] | None = None
        self._accepting = False
        self._closed = False

    @property
    def closed(self) -> bool:
        return self._closed

    @property
    def pending(self) -> int:
        return self._queue.qsize()

    def start(self) -> None:
        if self._dispatcher is not None and not self._dispatcher.done():
            logger.debug("EventBus ya estaba en marcha")
            return
        self._closed = False
        self._accepting = True
        self._dispatcher = asyncio.create_task(self._dispatch_loop(), name="event-bus")
        logger.debug("EventBus iniciado con cola de tamaño %s", self._queue.maxsize)

    def subscribe(self, event_type: EventType, handler: EventHandler) -> None:
        handlers = self._handlers[event_type]
        if handler not in handlers:
            handlers.append(handler)
        logger.debug(
            "Suscripción a %s: %s (total=%s)",
            event_type,
            _handler_name(handler),
            len(handlers),
        )

    def unsubscribe(self, event_type: EventType, handler: EventHandler) -> None:
        handlers = self._handlers.get(event_type)
        if not handlers or handler not in handlers:
            logger.debug(
                "Desuscripción ignorada: %s no estaba suscrito a %s",
                _handler_name(handler),
                event_type,
            )
            return
        handlers.remove(handler)
        logger.debug("Desuscripción de %s: %s", event_type, _handler_name(handler))

    async def publish(self, event: BaseEvent) -> None:
        if not self._accepting:
            logger.warning(
                "Evento descartado porque el bus no acepta publicaciones: type=%s id=%s",
                event.type,
                event.event_id,
            )
            return
        trace.debug(
            "Publicando evento type=%s id=%s source=%s cola=%s/%s",
            event.type,
            event.event_id,
            event.source,
            self._queue.qsize(),
            self._queue.maxsize,
        )
        try:
            self._queue.put_nowait(event)
        except asyncio.QueueFull:
            logger.warning(
                "Cola de eventos llena; se descarta type=%s id=%s source=%s",
                event.type,
                event.event_id,
                event.source,
            )

    async def close(self, drain_timeout: float = DEFAULT_CLOSE_TIMEOUT) -> None:
        if self._closed:
            logger.debug("EventBus ya estaba cerrado")
            return
        self._accepting = False
        logger.debug("Cerrando EventBus; pendientes=%s", self._queue.qsize())
        try:
            async with asyncio.timeout(drain_timeout):
                await self._queue.join()
        except TimeoutError:
            logger.warning(
                "Timeout al vaciar la cola del EventBus; pendientes=%s",
                self._queue.qsize(),
            )
        self._closed = True
        dispatcher = self._dispatcher
        self._dispatcher = None
        if dispatcher is not None:
            dispatcher.cancel()
            try:
                await dispatcher
            except asyncio.CancelledError:
                logger.debug("Despachador del EventBus cancelado")
        logger.debug("EventBus cerrado")

    async def _dispatch_loop(self) -> None:
        logger.debug("Bucle de despacho del EventBus en ejecución")
        try:
            while True:
                event = await self._queue.get()
                try:
                    await self._dispatch(event)
                finally:
                    self._queue.task_done()
        except asyncio.CancelledError:
            logger.debug("Bucle de despacho del EventBus detenido")
            raise

    async def _dispatch(self, event: BaseEvent) -> None:
        handlers = list(self._handlers.get(event.type, ()))
        trace.debug(
            "Despachando type=%s id=%s handlers=%s",
            event.type,
            event.event_id,
            len(handlers),
        )
        # Los handlers se invocan en orden y deben devolver el control enseguida:
        # el I/O de red o de disco va en una tarea propia, no dentro del despacho.
        for handler in handlers:
            started = time.perf_counter()
            name = _handler_name(handler)
            trace.debug(
                "Invocando handler %s para type=%s id=%s",
                name,
                event.type,
                event.event_id,
            )
            try:
                await handler(event)
            except Exception as exc:
                elapsed_ms = (time.perf_counter() - started) * 1000
                logger.exception(
                    "Handler %s falló para type=%s id=%s tras %.2f ms",
                    name,
                    event.type,
                    event.event_id,
                    elapsed_ms,
                )
                if event.type is not EventType.ERROR_OCCURRED:
                    await self.publish(
                        ErrorOccurred(
                            source="event_bus",
                            message=str(exc),
                            error_type=type(exc).__name__,
                            origin=name,
                        )
                    )
            else:
                elapsed_ms = (time.perf_counter() - started) * 1000
                trace.debug(
                    "Handler %s terminó type=%s id=%s en %.2f ms",
                    name,
                    event.type,
                    event.event_id,
                    elapsed_ms,
                )
                if elapsed_ms > SLOW_HANDLER_MS:
                    logger.info(
                        "Handler lento %s type=%s id=%s en %.0f ms",
                        name,
                        event.type,
                        event.event_id,
                        elapsed_ms,
                    )


def _handler_name(handler: EventHandler) -> str:
    return getattr(handler, "__qualname__", repr(handler))
