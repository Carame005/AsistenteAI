"""Ciclo de vida de la aplicación."""

from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from localcompanion.ai.conversation_manager import ConversationManager
from localcompanion.ai.gpu_fallback import GPU_LAYERS, GpuFallback, fallback_port
from localcompanion.ai.llm_client import LLMClient
from localcompanion.ai.llm_factory import create_llm_client
from localcompanion.ai.llm_server import restart_server
from localcompanion.ai.prompt_manager import PromptManager
from localcompanion.ai.user_profile import load_owner_profile
from localcompanion.avatar.portrait import PortraitReference
from localcompanion.behavior.behavior_manager import BehaviorManager
from localcompanion.behavior.behavior_state import (
    apply_behavior_state,
    apply_unanswered_mode,
    load_behavior_state,
)
from localcompanion.core.config import DEFAULT_CONFIG_PATH, Settings, load_settings
from localcompanion.core.event_bus import EventBus
from localcompanion.core.gpu_status import log_gpu_status
from localcompanion.core.launch_session import SESSION_PATH
from localcompanion.core.logging_setup import (
    install_asyncio_exception_handler,
    setup_logging,
    shutdown_logging,
)
from localcompanion.core.paths import resource_path, writable_root
from localcompanion.core.scheduler import Scheduler
from localcompanion.core.state_manager import AppState, StateManager
from localcompanion.integrations.discord_policy import ensure_channel_slot
from localcompanion.integrations.discord_state import apply_discord_state, load_discord_state
from localcompanion.integrations.discord_text import DiscordTextBot
from localcompanion.memory.database import Database
from localcompanion.memory.memory_manager import MemoryManager
from localcompanion.perception.audio_listener import AudioListener
from localcompanion.perception.change_detector import ChangeDetector
from localcompanion.perception.ocr.base import OcrEngine
from localcompanion.perception.ocr.windows_ocr import WindowsOcrEngine
from localcompanion.perception.perception_state import (
    apply_perception_state,
    load_perception_state,
)
from localcompanion.perception.screen_analyzer import ScreenAnalyzer
from localcompanion.perception.screen_capture import ScreenCapture
from localcompanion.perception.screen_image import ScreenImageProvider
from localcompanion.perception.screen_watcher import CurrentWindowReader, ScreenWatcher
from localcompanion.perception.window_info import WindowReader
from localcompanion.personality.emotion_manager import EmotionManager
from localcompanion.personality.personality_engine import load_prompt_fragments
from localcompanion.users.identity import IdentityStore
from localcompanion.users.permissions import can_see_owner_profile, can_use_persistent_memory
from localcompanion.users.secrets import ensure_secret_slots
from localcompanion.voice.engines.base_engine import TTSBackend
from localcompanion.voice.engines.engine_router import create_tts_backend
from localcompanion.voice.playback.audio_player import AudioPlayer
from localcompanion.voice.speech_input import SpeechInputManager
from localcompanion.voice.stt.stt_engine import FasterWhisperEngine, STTEngine
from localcompanion.voice.stt.vad_engine import VADEngine
from localcompanion.voice.voice_installer import VoiceInstaller
from localcompanion.voice.voice_library import VoiceLibrary
from localcompanion.voice.voice_manager import VoiceManager
from localcompanion.voice.voice_preview import VoicePreview
from localcompanion.voice.voice_state import apply_voice_state, load_voice_state

logger = logging.getLogger(__name__)

SHUTDOWN_TIMEOUT_SECONDS = 5.0


class Application:
    """Arranca el núcleo, permite pausar y cierra los recursos en orden."""

    def __init__(
        self,
        config_path: Path | str = DEFAULT_CONFIG_PATH,
        *,
        llm_client: LLMClient | None = None,
        tts_engine: TTSBackend | None = None,
        audio_player: AudioPlayer | None = None,
        stt_engine: STTEngine | None = None,
        audio_listener: AudioListener | None = None,
        vad_engine: VADEngine | None = None,
        screen_capture: ScreenCapture | None = None,
        ocr_engine: OcrEngine | None = None,
        window_reader: WindowReader | None = None,
    ) -> None:
        given = Path(config_path)
        self.config_path = given if given.is_absolute() else resource_path(str(given))
        self.settings: Settings | None = None
        self.bus: EventBus | None = None
        self.state: StateManager | None = None
        self.scheduler: Scheduler | None = None
        self.conversation: ConversationManager | None = None
        self.emotions: EmotionManager | None = None
        self.voice: VoiceManager | None = None
        self.voice_library: VoiceLibrary | None = None
        self.voice_installer: VoiceInstaller | None = None
        self.voice_preview: VoicePreview | None = None
        self.audio_player: AudioPlayer | None = None
        self.speech: SpeechInputManager | None = None
        self.screen_watcher: ScreenWatcher | None = None
        self.memory: MemoryManager | None = None
        self.identity: IdentityStore | None = None
        self.discord: DiscordTextBot | None = None
        self.behavior: BehaviorManager | None = None
        self.gpu_fallback: GpuFallback | None = None
        self.startup_notices: list[str] = []
        self._server_lock = asyncio.Lock()
        self._llm_client = llm_client
        self._tts_engine = tts_engine
        self._audio_player = audio_player
        self._stt_engine = stt_engine
        self._audio_listener = audio_listener
        self._vad_engine = vad_engine
        self._screen_capture = screen_capture
        self._ocr_engine = ocr_engine
        self._window_reader = window_reader
        self._stop = asyncio.Event()
        self._started = False
        self._shutting_down = False
        self._shutdown_done = asyncio.Event()

    async def start(self) -> None:
        if self._started:
            logger.debug("Application.start ignorado: ya estaba iniciada")
            return

        self.startup_notices = []
        self._shutting_down = False
        self._shutdown_done = asyncio.Event()
        self.settings = load_settings(self.config_path, self.startup_notices)
        voice_state = load_voice_state(notices=self.startup_notices)
        self.settings = self.settings.model_copy(
            update={"voice": apply_voice_state(self.settings.voice, voice_state)}
        )
        stt_update: dict[str, object] = {}
        if "input_device" in voice_state.model_fields_set:
            stt_update["input_device"] = voice_state.input_device
        if voice_state.listen_mode in {"push_to_talk", "continuous"}:
            stt_update["listen_mode"] = voice_state.listen_mode
        if voice_state.headphones_mode is not None:
            stt_update["headphones_mode"] = voice_state.headphones_mode
        if stt_update:
            self.settings = self.settings.model_copy(
                update={"stt": self.settings.stt.model_copy(update=stt_update)}
            )
        perception_state = load_perception_state(notices=self.startup_notices)
        self.settings = self.settings.model_copy(
            update={
                "perception": apply_perception_state(self.settings.perception, perception_state)
            }
        )
        discord_state = load_discord_state(notices=self.startup_notices)
        self.settings = self.settings.model_copy(
            update={
                "discord": self.settings.discord.model_copy(
                    update={
                        "enabled": apply_discord_state(
                            self.settings.discord.enabled,
                            discord_state,
                        )
                    }
                )
            }
        )
        behavior_state = load_behavior_state(notices=self.startup_notices)
        initiative_enabled = apply_behavior_state(
            self.settings.behavior.autonomous_actions_enabled,
            behavior_state,
        )
        unanswered_mode = apply_unanswered_mode(
            self.settings.behavior.unanswered_mode,
            behavior_state,
        )
        memory_enabled = self.settings.memory.enabled
        if perception_state.memory_enabled is not None:
            memory_enabled = perception_state.memory_enabled
        setup_logging(self.settings.logging)
        install_asyncio_exception_handler(asyncio.get_running_loop())
        logger.info("Arrancando %s", self.settings.app.name)
        logger.debug("Ruta de configuración: %s", self.config_path)

        self.bus = EventBus()
        self.bus.start()
        self.state = StateManager(self.bus)
        self.scheduler = Scheduler(self.bus, is_paused=self._is_paused)
        client = self._llm_client or create_llm_client(self.settings.llm)
        prompts = PromptManager(
            load_prompt_fragments(
                resource_path("config", "AIRI_SYSTEM_PROMPT.MD"),
                resource_path("config", "personality.yaml"),
            )
        )
        try:
            database = Database(self.settings.memory.database_path)
            self.memory = MemoryManager(
                database,
                enabled=memory_enabled,
                recent_limit=self.settings.memory.recent_message_limit,
                context_expiry_days=self.settings.memory.context_expiry_days,
            )
            stored = self.memory.preference("memory_enabled")
            if perception_state.memory_enabled is None and stored is not None:
                self.memory.enabled = stored == "true"
            self.memory.start_session()
        except Exception:
            logger.exception("No se pudo abrir la memoria; la sesión seguirá sin persistencia")
            self.startup_notices.append(
                "No se pudo abrir la memoria. Esta sesión puede no guardarse."
            )
            self.memory = None
        try:
            ensure_secret_slots()
            ensure_channel_slot()
            self.identity = IdentityStore()
        except Exception:
            logger.exception("No se pudo preparar la identidad; el chat de escritorio sigue")
            self.startup_notices.append(
                "No se pudo preparar la identidad. El chat de este equipo sigue."
            )
            self.identity = None
        self.conversation = ConversationManager(
            self.bus,
            self.state,
            client,
            self.settings.llm,
            recent_message_limit=self.settings.memory.recent_message_limit,
            prompt_manager=prompts,
            memory=self.memory,
            vision_retry_seconds=self.settings.perception.vision_retry_seconds,
            owner_profile=load_owner_profile(resource_path("config", "profiles", "carlos.md")),
            persist_memory=self._persist_memory,
            show_owner_profile=self._show_owner_profile,
            memory_user_id=self._memory_user_id,
            context_char_budget=self.settings.memory.context_char_budget,
        )
        if self.memory is not None:
            self.conversation.restore_messages(self.memory.recent_messages())
        self.conversation.start()
        try:
            library = VoiceLibrary(self.settings.voice.voices_dir)
            library.scan()
            engine = self._tts_engine or create_tts_backend(library)
            player = self._audio_player or AudioPlayer(
                volume=self.settings.voice.volume,
                device=self.settings.voice.output_device,
            )
            self.voice_library = library
            self.audio_player = player
            self.voice_installer = VoiceInstaller(
                library,
                max_download_mb=self.settings.voice.max_download_mb,
            )
            self.voice_preview = VoicePreview(library, engine, player)
            self.voice = VoiceManager(
                self.bus,
                self.state,
                engine,
                player,
                enabled=self.settings.voice.enabled,
                active_voice_id=self.settings.voice.active_voice_id,
                speech_rate=self.settings.voice.speech_rate,
                muted=voice_state.muted,
                is_paused=self._is_paused,
                mouth_open_threshold=self.settings.avatar.mouth_open_threshold,
                mouth_close_ms=self.settings.avatar.mouth_close_ms,
                playback_allowed=self.conversation.speech_allowed,
            )
            self.voice.start()
        except Exception:
            logger.exception("No se pudo iniciar la voz; el chat de texto sigue activo")
            self.startup_notices.append("La voz no está disponible. El chat de texto sigue activo.")
            self.voice = None
        try:
            listener = self._audio_listener or AudioListener(
                enabled=self.settings.stt.enabled,
                max_record_seconds=self.settings.stt.max_record_seconds,
                device=self.settings.stt.input_device,
                is_paused=self._is_paused,
            )
            stt = self._stt_engine or FasterWhisperEngine(
                model=self.settings.stt.model,
                device=self.settings.stt.device,
                compute_type=self.settings.stt.compute_type,
                language=self.settings.stt.language,
                models_dir=self.settings.stt.models_dir,
                initial_prompt=self.settings.stt.initial_prompt,
                vram_budget_mb=self.settings.stt.vram_budget_mb,
            )
            self.speech = SpeechInputManager(
                self.bus,
                self.state,
                listener,
                self._vad_engine or VADEngine(),
                stt,
                voice=self.voice,
                review_before_send=self.settings.stt.review_before_send,
                interrupt_tts=self.settings.stt.interrupt_tts,
                listen_mode=self.settings.stt.listen_mode,
                silence_seconds=self.settings.stt.silence_seconds,
                min_speech_seconds=self.settings.stt.min_speech_seconds,
                headphones_mode=self.settings.stt.headphones_mode,
                barge_in_min_speech_ms=self.settings.stt.barge_in_min_speech_ms,
                cancel_response=self.conversation.cancel,
            )
        except Exception:
            logger.exception("No se pudo iniciar el micrófono")
            self.startup_notices.append(
                "El micrófono no está disponible. Puedes seguir escribiendo."
            )
            self.speech = None
        self.emotions = EmotionManager(
            self.bus,
            decay_seconds=self.settings.avatar.emotion_decay_seconds,
            talking_hold_ms=self.settings.avatar.talking_hold_ms,
            voice_drives_talking=lambda: self.voice is not None and self.voice.can_speak,
        )
        self.emotions.start()
        try:
            analyzer = ScreenAnalyzer(
                self.bus,
                self.state,
                self._ocr_engine or WindowsOcrEngine(self.settings.perception.ocr_language),
                summary_max_chars=self.settings.perception.summary_max_chars,
                still_allowed=lambda: (
                    self.screen_watcher is not None and self.screen_watcher.still_allowed()
                ),
            )
            windows = self._window_reader or WindowReader()
            watcher = ScreenWatcher(
                self.bus,
                self._screen_capture or ScreenCapture(),
                ChangeDetector(self.settings.perception.change_threshold),
                analyzer,
                windows,
                enabled=self.settings.perception.screen_observation_enabled,
                excluded_applications=self.settings.perception.excluded_applications,
                analyze_on_significant_change=self.settings.perception.analyze_on_significant_change,
                save_screenshots=self.settings.perception.save_screenshots,
                is_paused=self._is_paused,
                force_analysis_seconds=self.settings.perception.force_analysis_seconds,
                capture_active_window=self.settings.perception.capture_active_window,
                contexts_dir=resource_path(str(self.settings.perception.contexts_dir)),
                ocr_max_chars=self.settings.perception.ocr_max_chars,
                jit_capture=self.settings.perception.jit_capture,
                capture_interval_seconds=self.settings.perception.capture_interval_seconds,
                capture_interval_max_seconds=self.settings.perception.capture_interval_max_seconds,
            )
            self.screen_watcher = watcher
            provider = ScreenImageProvider(
                analyzer,
                enabled=self.settings.perception.vision_enabled,
                max_side=self.settings.perception.vision_max_side,
                max_age_seconds=self.settings.perception.vision_max_age_seconds,
                still_allowed=watcher.still_allowed,
            )
            self.conversation.set_screen_image(provider.latest)
            portrait = PortraitReference(resource_path(str(self.settings.avatar.expressions_dir)))
            self.conversation.set_identity_image(portrait.jpeg)
            self.conversation.set_observation(
                refresh_observation=watcher.refresh_for_turn,
                window_reader=CurrentWindowReader(watcher),
                observation_enabled=watcher.still_allowed,
                observation_max_tokens=self.settings.perception.observation_max_tokens,
            )
            self.scheduler.every(
                "screen-watch",
                lambda: watcher.current_interval,
                watcher.tick,
            )
        except Exception:
            logger.exception("No se pudo iniciar la observación de pantalla")
            self.startup_notices.append("La observación de pantalla no está disponible.")
            self.screen_watcher = None
        conversation = self.conversation
        if (
            self._llm_client is None
            and self.settings.llm.game_cpu_fallback
            and conversation is not None
        ):
            root = writable_root()
            self.gpu_fallback = GpuFallback(
                root,
                port=fallback_port(self.settings.llm.base_url),
                api_key_env=self.settings.llm.api_key_env,
                session_path=root / SESSION_PATH,
                contexts_dir=resource_path(str(self.settings.perception.contexts_dir)),
                busy=lambda: conversation.busy,
            )
        self.behavior = BehaviorManager(
            self.bus,
            self.state,
            self.settings.behavior,
            initiative_enabled=initiative_enabled,
            unanswered_mode=unanswered_mode,
            observation_enabled=lambda: (
                self.screen_watcher is not None and self.screen_watcher.enabled
            ),
            request_comment=conversation.request_spontaneous,
            cancel_comment=conversation.cancel_spontaneous,
            defer_spontaneous=(
                None if self.gpu_fallback is None else self.gpu_fallback.comments_deferred
            ),
        )
        self.behavior.start()
        self.scheduler.every(
            "llm-health",
            self.settings.llm.health_check_interval_seconds,
            self.conversation.check_health,
            run_when_paused=True,
        )
        self.scheduler.every(
            "runtime-metrics",
            60.0,
            self._log_runtime_metrics,
            run_when_paused=True,
        )
        if self.gpu_fallback is not None:
            self.scheduler.every(
                "gpu-fallback",
                self.gpu_fallback.sample_seconds,
                self.gpu_fallback.tick,
                run_when_paused=True,
            )
        if self.identity is not None and self.bus is not None and self.conversation is not None:
            try:
                self.discord = DiscordTextBot(
                    self.bus,
                    self.identity,
                    enabled=self.settings.discord.enabled,
                    is_paused=self._is_paused,
                    is_busy=lambda: self.conversation is not None and self.conversation.busy,
                    memory=self.memory,
                    incoming_text_limit=self.settings.discord.incoming_text_limit,
                    rate_limit_count=self.settings.discord.rate_limit_count,
                    rate_limit_window_seconds=self.settings.discord.rate_limit_window_seconds,
                )
                self.discord.start()
            except Exception:
                logger.exception("No se pudo preparar Discord; el chat de escritorio sigue")
                self.startup_notices.append(
                    "Discord no está disponible. El chat de este equipo sigue."
                )
                self.discord = None
        await self.state.set_state(AppState.IDLE, reason="startup")
        await self.conversation.check_health()
        self._started = True
        self._stop.clear()
        await self._log_runtime_metrics()
        logger.info("Aplicación en estado %s", self.state.state)

    async def pause(self) -> None:
        state = self._require_state()
        logger.debug("Solicitud de pausa")
        await state.pause()

    async def resume(self) -> None:
        state = self._require_state()
        logger.debug("Solicitud de reanudación")
        await state.resume()

    async def run_forever(self) -> None:
        await self.start()
        logger.debug("Esperando señal de parada")
        try:
            await self._stop.wait()
        except asyncio.CancelledError:
            logger.info("Ejecución cancelada")
            raise
        finally:
            await self.shutdown()

    def request_stop(self) -> None:
        if self._stop.is_set():
            logger.debug("La parada ya estaba pedida")
            return
        logger.debug("Parada solicitada")
        self._stop.set()

    async def wait_until_stopped(self) -> None:
        await self._stop.wait()

    async def shutdown(self) -> None:
        if self._shutdown_done.is_set():
            logger.debug("shutdown ignorado: ya había terminado")
            return
        if self._shutting_down:
            logger.debug("shutdown ignorado: ya estaba en curso")
            await self._shutdown_done.wait()
            return
        if not self._started:
            logger.debug("shutdown ignorado: la aplicación no llegó a arrancar")
            return

        self._shutting_down = True
        try:
            logger.info("Apagando la aplicación")
            state = self.state
            scheduler = self.scheduler
            bus = self.bus

            if state is not None and state.state is not AppState.SHUTTING_DOWN:
                try:
                    await state.set_state(AppState.SHUTTING_DOWN, reason="shutdown")
                except Exception:
                    logger.exception("No se pudo marcar el estado SHUTTING_DOWN")

            if self.emotions is not None:
                try:
                    await self.emotions.close()
                except Exception:
                    logger.exception("Error al cerrar el gestor de emociones")

            if self.speech is not None:
                try:
                    async with asyncio.timeout(SHUTDOWN_TIMEOUT_SECONDS):
                        await self.speech.close()
                except TimeoutError:
                    logger.error("Timeout al cerrar la entrada de voz")
                except Exception:
                    logger.exception("Error al cerrar la entrada de voz")

            if self.voice is not None:
                try:
                    async with asyncio.timeout(SHUTDOWN_TIMEOUT_SECONDS):
                        await self.voice.close()
                except TimeoutError:
                    logger.error("Timeout al cerrar la voz")
                except Exception:
                    logger.exception("Error al cerrar la voz")

            if self.voice_installer is not None:
                try:
                    await self.voice_installer.aclose()
                except Exception:
                    logger.exception("Error al cerrar el instalador de voces")

            if self.behavior is not None:
                try:
                    async with asyncio.timeout(SHUTDOWN_TIMEOUT_SECONDS):
                        await self.behavior.aclose()
                except TimeoutError:
                    logger.error("Timeout al cerrar la iniciativa")
                    self.behavior.close()
                except Exception:
                    logger.exception("Error al cerrar la iniciativa")

            if self.discord is not None:
                try:
                    async with asyncio.timeout(SHUTDOWN_TIMEOUT_SECONDS):
                        await self.discord.close()
                except TimeoutError:
                    logger.error("Timeout al cerrar Discord")
                except Exception:
                    logger.exception("Error al cerrar Discord")

            if self.gpu_fallback is not None:
                try:
                    async with asyncio.timeout(90.0):
                        await self.gpu_fallback.restore_gpu()
                except TimeoutError:
                    logger.error("Timeout al devolver el modelo a la GPU")
                except Exception:
                    logger.exception("Error al devolver el modelo a la GPU")

            if self.conversation is not None:
                try:
                    async with asyncio.timeout(SHUTDOWN_TIMEOUT_SECONDS):
                        await self.conversation.close()
                except TimeoutError:
                    logger.error("Timeout al cerrar la conversación")
                except Exception:
                    logger.exception("Error al cerrar la conversación")

            if self.memory is not None:
                try:
                    self.memory.close()
                except Exception:
                    logger.exception("Error al cerrar la memoria")

            if scheduler is not None:
                try:
                    async with asyncio.timeout(SHUTDOWN_TIMEOUT_SECONDS):
                        await scheduler.shutdown()
                except TimeoutError:
                    logger.error("Timeout al apagar el scheduler")

            if bus is not None:
                try:
                    await bus.close(drain_timeout=SHUTDOWN_TIMEOUT_SECONDS)
                except Exception:
                    logger.exception("Error al cerrar el EventBus")

            self._started = False
            self._stop.set()
            pending = _pending_own_tasks()
            if pending:
                logger.warning("Tareas propias aún pendientes al apagar: %s", ", ".join(pending))
            await self._log_runtime_metrics()
            logger.info("Aplicación apagada")
            shutdown_logging()
        finally:
            self._shutdown_done.set()

    def _memory_user_id(self, platform: str, user_id: str) -> str:
        if self.identity is None:
            return "user_carlos"
        return self.identity.resolve(platform, user_id).internal_id

    def _persist_memory(self, platform: str, user_id: str) -> bool:
        if self.identity is None:
            return platform == "desktop"
        user = self.identity.resolve(platform, user_id)
        if not can_use_persistent_memory(user):
            return False
        if user.role == "owner":
            return platform == "desktop" or self.memory is not None
        return self.memory is not None and self.memory.has_consent(user.internal_id)

    def _show_owner_profile(self, platform: str, user_id: str) -> bool:
        if self.identity is None:
            return platform == "desktop" and user_id in {"local", "user_carlos"}
        return can_see_owner_profile(self.identity.resolve(platform, user_id))

    async def _log_runtime_metrics(self) -> None:
        pending = _pending_own_tasks()
        queue = self.bus.pending if self.bus is not None else 0
        llm = None if self.conversation is None else self.conversation.llm_available
        logger.info(
            "Métricas tareas=%s cola_bus=%s llm=%s",
            len(pending),
            queue,
            llm,
        )
        try:
            import psutil
        except ImportError:
            psutil = None
        if psutil is not None:
            rss_mb = psutil.Process().memory_info().rss / (1024 * 1024)
            logger.debug("Métricas ram_mb=%.1f", rss_mb)
        server_log = writable_root() / "logs" / "llm" / "llama-server.log"
        await asyncio.to_thread(log_gpu_status, server_log)

    @property
    def gpu_layers(self) -> str:
        if self.gpu_fallback is None:
            return GPU_LAYERS
        return self.gpu_fallback.gpu_layers

    async def restart_llm_server(self, model: Path) -> None:
        """Reinicia el servidor propio conservando si las capas están en CPU."""
        settings = self.settings
        if settings is None:
            raise RuntimeError("La configuración no está cargada.")
        root = writable_root()
        async with self._server_lock:
            await asyncio.to_thread(
                restart_server,
                root,
                model,
                port=fallback_port(settings.llm.base_url),
                api_key_env=settings.llm.api_key_env,
                session_path=root / SESSION_PATH,
                gpu_layers=self.gpu_layers,
            )

    def _is_paused(self) -> bool:
        return self.state is not None and self.state.is_paused

    def _require_state(self) -> StateManager:
        if self.state is None:
            raise RuntimeError("La aplicación no está iniciada")
        return self.state


_OWN_TASKS = {
    "event-bus",
    "conversation",
    "conversation-stale",
    "emotion-decay",
    "emotion-talking",
    "voice-synth",
    "voice-play",
    "voice-mouth",
    "speech-continuous",
    "behavior-idle",
    "discord-text",
    "discord-reply",
    "discord-flush",
    "ui-user-message",
}


def _pending_own_tasks() -> list[str]:
    current = asyncio.current_task()
    names: list[str] = []
    for task in asyncio.all_tasks():
        if task is current or task.done():
            continue
        name = task.get_name()
        if name in _OWN_TASKS or name.startswith("job:"):
            names.append(name)
    return names
