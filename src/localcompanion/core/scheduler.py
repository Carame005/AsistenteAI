"""Scheduler de tareas periódicas y diferidas."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable

from localcompanion.core.event_bus import EventBus
from localcompanion.core.events import ErrorOccurred

logger = logging.getLogger(__name__)

Job = Callable[[], Awaitable[None]]


class Scheduler:
    """Ejecuta jobs con nombre y los cancela al apagar."""

    def __init__(self, bus: EventBus, is_paused: Callable[[], bool]) -> None:
        self._bus = bus
        self._is_paused = is_paused
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._closed = False

    def every(
        self,
        name: str,
        interval: float | Callable[[], float],
        coro_fn: Job,
        *,
        run_when_paused: bool = False,
    ) -> None:
        self._ensure_open(name)
        self._replace(name)
        logger.debug(
            "Job periódico registrado name=%s interval=%s run_when_paused=%s",
            name,
            interval if isinstance(interval, float | int) else "adaptativo",
            run_when_paused,
        )

        async def loop() -> None:
            try:
                while True:
                    wait = interval() if callable(interval) else interval
                    await asyncio.sleep(max(0.0, float(wait)))
                    if self._is_paused() and not run_when_paused:
                        logger.debug("Job %s omitido: aplicación en pausa", name)
                        continue
                    await self._run(name, coro_fn)
            except asyncio.CancelledError:
                logger.debug("Job periódico %s cancelado", name)
                raise

        self._tasks[name] = asyncio.create_task(loop(), name=f"job:{name}")

    def once(self, name: str, delay: float, coro_fn: Job) -> None:
        self._ensure_open(name)
        self._replace(name)
        logger.debug("Job único registrado name=%s delay=%s", name, delay)

        async def runner() -> None:
            try:
                await asyncio.sleep(delay)
                if self._is_paused():
                    logger.debug("Job único %s omitido: aplicación en pausa", name)
                    return
                await self._run(name, coro_fn)
            except asyncio.CancelledError:
                logger.debug("Job único %s cancelado", name)
                raise
            finally:
                current = self._tasks.get(name)
                if current is asyncio.current_task():
                    self._tasks.pop(name, None)

        self._tasks[name] = asyncio.create_task(runner(), name=f"job:{name}")

    async def shutdown(self) -> None:
        self._closed = True
        tasks = list(self._tasks.items())
        logger.debug("Apagando scheduler; jobs=%s", [name for name, _ in tasks])
        for _, task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*(task for _, task in tasks), return_exceptions=True)
        self._tasks.clear()
        logger.debug("Scheduler apagado")

    def _ensure_open(self, name: str) -> None:
        if self._closed:
            raise RuntimeError(f"El scheduler está cerrado; no se puede registrar {name}")

    def _replace(self, name: str) -> None:
        existing = self._tasks.pop(name, None)
        if existing is not None:
            logger.debug("Sustituyendo job existente %s", name)
            existing.cancel()

    async def _run(self, name: str, coro_fn: Job) -> None:
        started = time.perf_counter()
        logger.debug("Job %s iniciado", name)
        try:
            await coro_fn()
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            elapsed_ms = (time.perf_counter() - started) * 1000
            logger.exception("Job %s falló tras %.2f ms", name, elapsed_ms)
            await self._bus.publish(
                ErrorOccurred(
                    source="scheduler",
                    message=str(exc),
                    error_type=type(exc).__name__,
                    origin=name,
                )
            )
        else:
            elapsed_ms = (time.perf_counter() - started) * 1000
            logger.debug("Job %s terminado en %.2f ms", name, elapsed_ms)
