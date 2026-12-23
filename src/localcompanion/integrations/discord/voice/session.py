"""Conexión, recepción, reconexión y desconexión de la prueba de voz."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass

import discord
from discord.ext import voice_recv

from localcompanion.integrations.discord.voice.consent import require_consent
from localcompanion.integrations.discord.voice.ledger import ReceiveLedger
from localcompanion.integrations.discord.voice.sink import ProbeSink

logger = logging.getLogger("localcompanion.discord.voice")


@dataclass
class ProbeResult:
    joined: bool
    listening: bool
    dave_ready: bool
    reconnected: bool
    disconnected: bool
    ledger: ReceiveLedger


def load_opus() -> None:
    if not discord.opus.is_loaded():
        discord.opus._load_default()
    if not discord.opus.is_loaded():
        raise RuntimeError("No se pudo cargar Opus. discord.py incluye la DLL en discord/bin.")


async def run_probe(
    *,
    token: str,
    channel_id: int,
    seconds: float,
    consent: bool,
    reconnect: bool = False,
) -> ProbeResult:
    require_consent(consent)
    if not token:
        raise RuntimeError("Falta el token del bot. No se inicia la prueba.")
    load_opus()

    intents = discord.Intents.none()
    intents.guilds = True
    intents.voice_states = True
    client = discord.Client(intents=intents)
    ledger = ReceiveLedger()
    result = ProbeResult(
        joined=False,
        listening=False,
        dave_ready=False,
        reconnected=False,
        disconnected=False,
        ledger=ledger,
    )
    finished = asyncio.Event()

    @client.event
    async def on_ready() -> None:
        try:
            ledger.bot_user_id = client.user.id if client.user else None
            await _listen_once(client, channel_id, seconds, ledger, result)
            if reconnect:
                await _listen_once(client, channel_id, seconds, ledger, result)
                result.reconnected = result.joined and result.disconnected
        except Exception:
            logger.exception("La prueba de voz terminó con error")
        finally:
            await _shutdown(client, result)
            finished.set()

    async with client:
        starter = asyncio.create_task(client.start(token), name="discord-voice-probe")
        waiter = asyncio.create_task(finished.wait(), name="discord-voice-probe-done")
        try:
            done, _pending = await asyncio.wait(
                {starter, waiter},
                return_when=asyncio.FIRST_COMPLETED,
            )
            if starter in done and not finished.is_set():
                starter.result()
                raise RuntimeError("El cliente de Discord terminó antes de la prueba.")
        finally:
            waiter.cancel()
            if not client.is_closed():
                await client.close()
            if not starter.done():
                starter.cancel()
            try:
                await starter
            except (asyncio.CancelledError, discord.ConnectionClosed):
                pass
    return result


async def _listen_once(
    client: discord.Client,
    channel_id: int,
    seconds: float,
    ledger: ReceiveLedger,
    result: ProbeResult,
) -> None:
    channel = client.get_channel(channel_id)
    if channel is None:
        channel = await client.fetch_channel(channel_id)
    if not isinstance(channel, discord.VoiceChannel):
        raise RuntimeError("El canal indicado no es un canal de voz.")

    voice = await channel.connect(
        cls=voice_recv.VoiceRecvClient,
        self_deaf=False,
        self_mute=True,
        reconnect=True,
    )
    result.joined = True
    result.disconnected = False
    try:
        await _wait_for_dave(voice, seconds=8.0)
        result.dave_ready = _dave_ready(voice)
        sink = ProbeSink(ledger)
        voice.listen(sink, after=_listen_finished)
        result.listening = True
        logger.info(
            "Escuchando canal de voz. dave_ready=%s bot=%s",
            result.dave_ready,
            ledger.bot_user_id,
        )
        await asyncio.sleep(seconds)
    finally:
        await _leave(voice)
        result.listening = False
        result.disconnected = True


async def _wait_for_dave(voice: voice_recv.VoiceRecvClient, *, seconds: float) -> None:
    try:
        async with asyncio.timeout(seconds):
            while not _dave_ready(voice):  # noqa: ASYNC110
                # discord.py no publica un evento cuando la sesión DAVE queda lista.
                await asyncio.sleep(0.2)
    except TimeoutError:
        logger.info("DAVE no quedó listo antes de empezar a escuchar")


def _dave_ready(voice: voice_recv.VoiceRecvClient) -> bool:
    from localcompanion.integrations.discord.voice.dave_bridge import dave_session

    session = dave_session(voice)
    return bool(session is not None and getattr(session, "ready", False))


def _listen_finished(error: Exception | None) -> None:
    if error is not None:
        logger.error("La recepción se detuvo: %s", type(error).__name__)


async def _leave(voice: voice_recv.VoiceRecvClient) -> None:
    try:
        if voice.is_listening():
            voice.stop_listening()
    except Exception:
        logger.exception("No se pudo detener la recepción")
    try:
        if voice.is_connected():
            await voice.disconnect(force=True)
    except Exception:
        logger.exception("No se pudo desconectar del canal de voz")


async def _shutdown(client: discord.Client, result: ProbeResult) -> None:
    for voice in list(client.voice_clients):
        if isinstance(voice, voice_recv.VoiceRecvClient):
            await _leave(voice)
            result.disconnected = True
    if not client.is_closed():
        await client.close()
