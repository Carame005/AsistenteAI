# LocalCompanion — Plan maestro del proyecto

> **Objetivo:** construir un compañero virtual de escritorio para Windows 11, local-first, con personalidad de entretenimiento, avatar PNG, conversación por texto y voz, observación contextual de pantalla y capacidad de iniciar interacciones de forma prudente.
>
> **Documento para agentes de programación:** este archivo define el alcance, la arquitectura, las fases de desarrollo y los criterios de aceptación. Debe utilizarse como fuente principal de contexto antes de modificar el proyecto.

---

## 1. Instrucciones generales para el agente

Antes de escribir código:

1. Lee este documento completo y revisa la estructura real del repositorio.
2. Comprueba qué partes ya existen. **No sobrescribas ni recrees trabajo funcional** sin necesidad.
3. Propón un plan breve para la tarea concreta y señala archivos que vas a modificar.
4. Implementa en cambios pequeños y coherentes.
5. Ejecuta las pruebas pertinentes y añade pruebas para la funcionalidad nueva.
6. Actualiza la documentación cuando cambien interfaces, configuración o comportamiento.
7. No introduzcas dependencias, servicios externos ni complejidad arquitectónica sin justificarlo.
8. No simules que una función está implementada si solo existe una interfaz o un placeholder.
9. Si hay una decisión importante sin especificar, presenta las alternativas y recomienda una; no tomes decisiones destructivas por tu cuenta.

### Principios no negociables

- **Local-first:** el funcionamiento normal debe poder realizarse en el equipo local. Las conexiones externas se limitarán a descargas, actualizaciones o funciones que el usuario active expresamente.
- **Monolito modular:** una sola aplicación Python organizada por módulos. No crear microservicios.
- **Asincronía:** usar `asyncio` para coordinar tareas concurrentes sin bloquear la interfaz.
- **Interfaces desacopladas:** LLM, TTS, STT, captura de pantalla y almacenamiento deben poder sustituirse sin reescribir el resto de la aplicación.
- **Seguridad y privacidad:** la observación de pantalla y el micrófono deben ser visibles, configurables y fáciles de pausar.
- **Control de acciones:** el LLM propone; los módulos de la aplicación validan y ejecutan. El modelo no debe controlar directamente la interfaz ni ejecutar comandos arbitrarios.
- **MVP primero:** priorizar un compañero que conversa y habla de forma estable antes de añadir automatismos complejos.
- **Calidad antes que cantidad:** evitar añadir funciones que no tengan una utilidad clara o criterios de aceptación verificables.

---

## 2. Visión del producto

LocalCompanion será un personaje virtual de escritorio que pueda:

- Conversar mediante texto.
- Escuchar al usuario mediante el micrófono y transcribir su voz.
- Responder mediante síntesis de voz.
- Mostrar un avatar PNG con expresiones intercambiables.
- Observar periódicamente la pantalla y extraer contexto relevante.
- Reaccionar a cambios de aplicación o actividad cuando resulte oportuno.
- Iniciar comentarios o preguntas de forma autónoma, con límites para no resultar molesto.
- Mantener contexto durante una sesión y recordar información seleccionada entre sesiones.
- Permitir configurar personalidad, comportamiento, voz, privacidad y frecuencia de observación.

### Personalidad inicial

El estilo inicial será el de un **entertainer**: curioso, expresivo, juguetón y con sentido del humor. Puede hacer comentarios espontáneos y reaccionar a lo que sucede en pantalla, pero no debe interrumpir constantemente.

La personalidad debe configurarse mediante archivos externos, no quedar incrustada en el código.

### Plataforma y alcance inicial

- Sistema operativo: Windows 11.
- Aplicación: escritorio.
- Avatar: PNG estático con varias expresiones.
- Interacción: texto y voz, utilizables de forma alterna.
- Memoria: híbrida (contexto reciente + recuerdos persistentes).
- Modelos: locales siempre que sea posible.
- No se requiere soporte multiplataforma en la primera versión.

---

## 3. Hardware de referencia y restricciones

Equipo principal de desarrollo y ejecución:

- GPU: NVIDIA RTX 3060 de 12 GB de VRAM.
- CPU: AMD Ryzen 7 7800X3D.
- RAM: 32 GB.

Diseñar pensando en recursos compartidos. El LLM y el modelo multimodal pueden competir por la VRAM; no se debe asumir que ambos pueden permanecer cargados a la vez.

Requisitos técnicos:

- Permitir configurar el endpoint y modelo del servidor LLM.
- Usar inicialmente una API HTTP compatible con OpenAI, como la que expone llama.cpp.
- No acoplar la aplicación a una marca o modelo concreto.
- Hacer análisis visual pesado bajo demanda o cuando un detector ligero lo justifique.
- Evitar enviar capturas completas al LLM continuamente.
- Registrar latencias y errores para poder detectar cuellos de botella.

---

## 4. Stack tecnológico propuesto

Las versiones concretas deben fijarse en `pyproject.toml` y comprobarse antes de instalar.

| Área | Tecnología inicial | Responsabilidad |
|---|---|---|
| Lenguaje | Python 3.12+ | Aplicación principal |
| Concurrencia | `asyncio` | Coordinación de tareas |
| HTTP | `httpx` | Comunicación con servicios locales |
| LLM | API HTTP compatible con OpenAI | Generación de respuestas |
| Interfaz de escritorio | PySide6 | Ventanas, controles y avatar |
| Captura de pantalla | MSS | Capturas periódicas |
| OCR | Adaptador intercambiable; evaluar PaddleOCR | Extraer texto visible |
| STT | faster-whisper | Transcripción de voz |
| VAD | Silero VAD | Detectar actividad vocal |
| TTS | Adaptadores; evaluar Piper y Kokoro | Síntesis de voz |
| Audio | Biblioteca compatible con reproducción/captura en Windows | Entrada y salida de audio |
| Persistencia | SQLite | Conversaciones y recuerdos |
| Configuración | PyYAML | Ajustes externos |
| Pruebas | pytest, pytest-asyncio | Pruebas unitarias y asíncronas |
| Calidad | Ruff y tipado gradual | Formato, lint y mantenibilidad |

No es obligatorio incorporar todas las tecnologías desde el primer sprint. Cada dependencia debe añadirse cuando se implemente el módulo que la necesita.

---

## 5. Arquitectura general

Se utilizará un **monolito modular**. Los módulos vivirán en el mismo proceso y se comunicarán mediante interfaces y un EventBus asíncrono.

```text
Usuario
  ├── Texto ───────────────────────────────┐
  └── Micrófono → VAD → STT ───────────────┤
                                           ▼
                                  Conversation Manager
                                           │
                                  Context Builder
                                           │
                                           ▼
                                       LLMClient
                                           │
                                Respuesta estructurada
                                           │
                       ┌───────────────────┼──────────────────┐
                       ▼                   ▼                  ▼
                 Voice Manager       Personality Engine   Memory Manager
                       │                   │                  │
                       ▼                   ▼                  │
                 Audio Player       Behavior Manager         │
                       │                   │                  │
                       ▼                   ▼                  │
                    Usuario              Avatar               │
                                           ▲                  │
                                           │                  │
Pantalla → Screen Watcher → Screen Analyzer ─────────────────┘
                                           │
                                        EventBus
```

### Responsabilidades por módulo

- `core`: ciclo de vida, EventBus, estado global, scheduler y coordinación.
- `ai`: cliente LLM, conversación, construcción de contexto, prompts y validación de respuestas.
- `perception`: observación de pantalla, OCR, detección de cambios y entrada de audio.
- `personality`: personalidad, emociones simuladas y decisión de comportamiento.
- `voice`: catálogo, instalación y selección de voces, TTS, STT, VAD y reproducción.
- `memory`: base de datos, persistencia, recuperación y gestión de recuerdos.
- `avatar`: ventana del personaje, expresiones y animaciones futuras.
- `ui`: ajustes, controles, panel de estado y gestión de privacidad.

### Regla de dependencias

Los módulos no deben importarse circularmente. `core` puede coordinar interfaces; los módulos de dominio deben depender de abstracciones y no de implementaciones concretas de otros módulos.

La UI no debe contener lógica de negocio. El avatar representa el estado que recibe; no decide por su cuenta qué debe decir el personaje.

---

## 6. Estructura inicial del repositorio

```text
LocalCompanion/
├── main.py
├── pyproject.toml
├── README.md
├── .gitignore
├── config/
│   ├── settings.yaml
│   ├── personality.yaml
│   └── behavior.yaml
├── src/
│   └── localcompanion/
│       ├── __init__.py
│       ├── core/
│       │   ├── application.py
│       │   ├── event_bus.py
│       │   ├── events.py
│       │   ├── state_manager.py
│       │   └── scheduler.py
│       ├── ai/
│       │   ├── llm_client.py
│       │   ├── conversation_manager.py
│       │   ├── context_builder.py
│       │   ├── prompt_manager.py
│       │   └── response_parser.py
│       ├── perception/
│       │   ├── screen_watcher.py
│       │   ├── screen_analyzer.py
│       │   ├── ocr_engine.py
│       │   ├── application_detector.py
│       │   └── audio_listener.py
│       ├── personality/
│       │   ├── personality_engine.py
│       │   ├── behavior_manager.py
│       │   └── emotion_manager.py
│       ├── voice/
│       │   ├── voice_manager.py
│       │   ├── voice_library.py
│       │   ├── voice_installer.py
│       │   ├── voice_preview.py
│       │   ├── models/
│       │   │   └── voice_profile.py
│       │   ├── engines/
│       │   │   ├── base_engine.py
│       │   │   ├── piper_engine.py
│       │   │   └── kokoro_engine.py
│       │   ├── stt/
│       │   │   ├── stt_engine.py
│       │   │   └── vad_engine.py
│       │   └── playback/
│       │       └── audio_player.py
│       ├── memory/
│       │   ├── database.py
│       │   ├── memory_manager.py
│       │   ├── retrieval.py
│       │   └── models.py
│       ├── avatar/
│       │   ├── avatar_window.py
│       │   ├── expression_manager.py
│       │   └── animation_manager.py
│       └── ui/
│           ├── main_window.py
│           ├── settings_window.py
│           ├── voice_settings.py
│           └── status_panel.py
├── assets/
│   ├── expressions/
│   └── icons/
├── voices/
│   └── .gitkeep
├── data/
│   └── .gitkeep
├── tests/
│   ├── unit/
│   └── integration/
└── docs/
    ├── ARCHITECTURE.md
    ├── MODULES.md
    └── ROADMAP.md
```

Esta estructura es una propuesta inicial, no una orden para crear todos los archivos vacíos de golpe. Crear cada archivo cuando comience su fase.

### Datos locales y Git

- `data/`: base de datos, conversaciones, recuerdos, cachés y preferencias privadas. Excluir de Git.
- `voices/`: modelos de voz descargados/importados. Excluir los binarios de Git.
- `assets/`: incluir únicamente recursos propios o con licencia compatible.
- No guardar capturas de pantalla por defecto.
- No incluir claves, tokens ni credenciales en el repositorio.

---

## 7. Sistema central y eventos

### EventBus

Implementar un EventBus asíncrono sencillo:

- Suscripción y desuscripción de handlers.
- Publicación de eventos tipados.
- Aislamiento de errores: un handler fallido no debe detener todo el bus.
- Colas acotadas cuando proceda para evitar acumulación ilimitada.
- Cierre ordenado al apagar la aplicación.
- Logging de errores y eventos relevantes, evitando registrar datos privados innecesarios.

No construir un sistema de mensajería distribuido. El objetivo es desacoplar módulos dentro del mismo proceso.

### Eventos iniciales

```text
USER_MESSAGE
USER_SPEECH_DETECTED
USER_SPEECH_TRANSCRIBED
SCREEN_CHANGED
APPLICATION_CHANGED
SCREEN_ANALYSIS_REQUESTED
SCREEN_ANALYSIS_COMPLETED
AI_RESPONSE_STARTED
AI_RESPONSE_COMPLETED
TTS_STARTED
TTS_COMPLETED
AVATAR_EXPRESSION_CHANGED
AUTONOMOUS_ACTION_REQUESTED
AUTONOMOUS_ACTION_APPROVED
AUTONOMOUS_ACTION_REJECTED
APP_PAUSED
APP_RESUMED
ERROR_OCCURRED
```

Cada evento debe tener un modelo de datos definido. Evitar diccionarios arbitrarios repartidos por el código.

### Estado global

Estados iniciales sugeridos:

```text
STARTING
IDLE
LISTENING
THINKING
SPEAKING
OBSERVING
PAUSED
ERROR
SHUTTING_DOWN
```

El estado global describe qué está haciendo la aplicación. El estado emocional simulado del personaje es independiente: por ejemplo, `curious`, `happy`, `surprised` o `sleepy`.

---

## 8. Módulo de IA y conversación

### LLMClient

Crear una interfaz abstracta con, como mínimo:

- `health_check()`
- `generate(...)`
- `stream(...)`

La implementación inicial se conectará a un servidor local llama.cpp mediante HTTP. La URL, modelo y parámetros deben venir de configuración.

### Conversation Manager

Responsabilidades:

1. Recibir mensajes de texto o transcripciones.
2. Recuperar contexto reciente y recuerdos relevantes.
3. Construir el prompt usando personalidad y contexto.
4. Solicitar respuesta al LLM.
5. Procesar la respuesta y validar cualquier propuesta de comportamiento.
6. Guardar la conversación.
7. Publicar eventos para voz y avatar.

Debe soportar streaming si el backend lo permite.

### Respuesta estructurada

Siempre que sea viable, separar el contenido hablado de los metadatos de comportamiento. Por ejemplo:

```json
{
  "text": "¡Vaya, has abierto el editor!",
  "emotion": "curious",
  "initiative": "reaction"
}
```

Este formato es ilustrativo. Debe validarse con un esquema tipado y tener un fallback seguro si el modelo devuelve datos incorrectos.

El modelo no puede emitir instrucciones ejecutables arbitrarias. Los campos aceptados deben ser limitados y validados.

### Gestión de fallos

- Si el servidor LLM no está disponible, la aplicación debe seguir abierta.
- Mostrar un estado de desconexión y permitir reintentar.
- No bloquear la UI mientras se genera una respuesta.
- Gestionar timeout, cancelación y respuestas incompletas.
- No perder mensajes del usuario silenciosamente.

---

## 9. Personalidad y comportamiento autónomo

Separar tres conceptos:

1. **Personality Engine:** define cómo se expresa el personaje.
2. **Emotion Manager:** mantiene un estado emocional simulado y transitorio.
3. **Behavior Manager:** decide si es oportuno iniciar una interacción.

### Configuración de personalidad

`config/personality.yaml` contendrá rasgos y pautas de comunicación. Ejemplo orientativo:

```yaml
name: LocalCompanion
style:
  archetype: entertainer
  playful: 0.8
  curious: 0.8
  humorous: 0.7
  expressive: 0.8
communication:
  concise_by_default: true
  use_emojis: false
  avoid_repetitive_jokes: true
```

Los valores son parámetros de diseño, no mediciones psicológicas.

### Comportamiento autónomo

Tipos de iniciativa:

- `REACTION`: reaccionar a un cambio relevante.
- `COMMENT`: hacer un comentario breve.
- `QUESTION`: preguntar algo relacionado con la actividad.
- `CONVERSATION`: iniciar una conversación cuando exista un motivo.
- `REPLY`: responder al usuario; máxima prioridad.

Prioridad inicial:

1. Mensaje o voz directa del usuario.
2. Respuesta pendiente de una interacción activa.
3. Evento importante de pantalla.
4. Comentario espontáneo.
5. Inicio de conversación sin estímulo.

### Antinterrupciones

Implementar:

- Cooldown global entre intervenciones espontáneas.
- Cooldown por tipo de evento para evitar repetir la misma reacción.
- Límite de intervenciones por intervalo.
- No hablar si el usuario está hablando o escribiendo.
- No iniciar conversación si la aplicación está pausada.
- No interrumpir una respuesta en curso salvo que el usuario hable o exista un evento de prioridad superior.
- Permitir desactivar por completo la iniciativa autónoma.

La frecuencia debe ser configurable y conservadora por defecto.

---

## 10. Observación de pantalla y percepción

La observación continua significa **capturar y detectar cambios con regularidad**, no ejecutar análisis multimodal pesado ni llamar al LLM continuamente.

### Screen Watcher

Responsabilidades:

- Capturar pantalla usando MSS.
- Detectar cambios con una comparación ligera.
- Identificar la aplicación/ventana activa cuando sea posible.
- Publicar eventos compactos.
- Respetar pausas, exclusiones y frecuencia configurada.

### Screen Analyzer

Responsabilidades:

- Analizar una captura solo cuando sea necesario.
- Extraer texto mediante OCR.
- Resumir el contexto visual.
- Usar un modelo multimodal local opcional cuando el análisis lo justifique.
- Devolver información estructurada y breve.

### Estrategia de análisis

1. Captura ligera periódica.
2. Detección de cambio significativo.
3. Identificación de aplicación/ventana.
4. OCR si puede aportar información.
5. Análisis multimodal solo si el evento requiere interpretación visual.
6. Enviar al sistema de conversación un resumen compacto, no una secuencia interminable de capturas.
7. En cada turno con observación activa, refrescar la captura de la ventana en primer plano y el OCR, e inyectar proceso, título, texto y la ficha opcional de `config/contexts/`.

### Privacidad

- Indicador visible cuando la observación esté activa.
- Control para pausar y reanudar.
- Lista de aplicaciones/ventanas excluidas.
- No capturar ni analizar cuando esté pausado.
- No guardar imágenes por defecto.
- Si se habilita el almacenamiento de capturas para depuración, pedir activación explícita y ofrecer borrado.
- No intentar eludir pantallas de bloqueo, permisos o controles de privacidad del sistema.

---

## 11. Sistema de voz intercambiable

El sistema de voz debe permitir elegir voces descargables, instalar nuevas voces, escuchar muestras y cambiar de voz sin modificar el código del personaje.

### Componentes

- `VoiceManager`: coordina selección y uso de la voz activa.
- `VoiceLibrary`: mantiene el catálogo local de voces instaladas y fuentes disponibles.
- `VoiceInstaller`: descarga, valida e instala modelos.
- `VoicePreview`: reproduce una muestra y permite probar texto personalizado.
- `TTSBackend`: interfaz común para motores de síntesis.
- `AudioPlayer`: reproduce, pausa y cancela audio.
- `STTEngine`: transcribe la voz del usuario.
- `VADEngine`: detecta actividad vocal.

### Motores iniciales

Evaluar e implementar de forma incremental:

- Piper.
- Kokoro.

No asumir que todos los motores tienen el mismo formato. Algunos usan un modelo por voz; otros comparten modelo y seleccionan un identificador de voz.

### Interfaz TTS común

La abstracción debe cubrir operaciones equivalentes a:

```python
class TTSBackend:
    async def list_voices(self): ...
    async def load_voice(self, voice_id: str): ...
    async def synthesize(self, text: str, voice_id: str, settings=None): ...
    async def unload(self): ...
    async def health_check(self): ...
```

El código es orientativo: adaptar tipos, retorno y sincronía al diseño real del proyecto.

### Perfil de voz

Cada voz instalada debe tener metadatos:

```yaml
id: spanish_voice_01
name: Spanish Voice
engine: piper
language: es
model_id: provider/model-name
voice_id: null
model_path: voices/spanish_voice_01/model.onnx
config_path: voices/spanish_voice_01/model.onnx.json
preview_path: voices/spanish_voice_01/preview.wav
source_url: https://example.invalid/model
license: "Consultar licencia original"
attribution: "Atribución indicada por el autor"
```

Los valores son ejemplos, no una fuente real de descarga. No inventar URLs, licencias ni atribuciones.

### Instalación de voces

- Mostrar nombre, idioma, motor, tamaño aproximado y licencia.
- Descargar únicamente desde fuentes identificables.
- Mostrar y exigir aceptación de licencias cuando corresponda.
- Validar archivos y rutas antes de registrarlos.
- Evitar sobrescribir voces existentes sin confirmación.
- Permitir eliminar una voz instalada.
- No ejecutar archivos descargados.
- Mantener la biblioteca de voces separada del código.

### Vista previa

La interfaz debe permitir:

- Escuchar una muestra incluida con la voz.
- Escribir una frase propia.
- Generar y escuchar esa frase con la voz seleccionada.
- Ajustar velocidad y volumen si el motor lo permite.
- Cancelar la reproducción.

### Voces personalizadas

Diseñar el modelo de datos para que en el futuro puedan importarse voces personalizadas o perfiles creados con herramientas compatibles. **No implementar clonación de voz en el MVP.** Cualquier función futura de clonación debe limitarse a voces propias o cuyo uso haya sido autorizado explícitamente; no debe facilitar la suplantación de personas.

### Interrupciones de audio

- Si el usuario empieza a hablar durante el TTS, detener o atenuar la reproducción según la política configurada.
- Las respuestas directas al usuario tienen prioridad sobre comentarios espontáneos.
- No acumular una cola larga de comentarios que se reproduzcan tarde.
- Publicar eventos de inicio, finalización y cancelación de TTS.

---

## 12. Avatar PNG

### MVP visual

- Ventana PySide6 sin bordes y con fondo transparente.
- Imagen PNG configurable.
- Siempre encima de otras ventanas, con opción para desactivarlo.
- Posición configurable y arrastrable.
- Tamaño ajustable.
- Mostrar/ocultar desde un control de la aplicación.
- Evitar que la ventana capture el foco al hablar o cambiar de expresión.

### Expresiones iniciales

```text
neutral
happy
curious
surprised
thinking
sleepy
```

El `ExpressionManager` selecciona el recurso visual según el estado recibido.

El avatar no decide cuándo hablar ni qué emoción tener: representa las decisiones del sistema de personalidad y conversación.

### Evolución futura

Mantener una interfaz que permita sustituir el PNG por Live2D u otro sistema 2D sin reescribir conversación, memoria o comportamiento. No implementar esa evolución en el MVP.

---

## 13. Memoria híbrida

Usar SQLite inicialmente. No incorporar una base vectorial ni embeddings hasta que exista una necesidad demostrada.

### Niveles de memoria

1. **Memoria de sesión:** mensajes recientes, actividad actual y temas pendientes.
2. **Memoria persistente:** preferencias y datos que el usuario haya decidido conservar.
3. **Memoria contextual:** recuperación de recuerdos cuando sean relevantes para una conversación.

### Tablas iniciales orientativas

- `conversations`
- `messages`
- `memories`
- `user_preferences`
- `observations`
- `configuration`

Añadir tablas solo cuando haya casos de uso claros. No almacenar cada captura de pantalla como recuerdo.

### Requisitos

- Persistir conversaciones según la configuración.
- Recuperar una ventana limitada de mensajes recientes.
- Permitir crear, consultar, corregir y eliminar recuerdos.
- Distinguir hechos confirmados de inferencias.
- Evitar guardar información sensible automáticamente.
- No convertir cualquier frase casual en un recuerdo persistente.
- Proporcionar una opción para desactivar la memoria.
- Mantener los datos en el equipo local.

---

## 14. Interfaz de usuario y configuración

La aplicación debe ofrecer controles claros sin sobrecargar la pantalla.

### Controles principales

- Abrir/cerrar panel.
- Mostrar/ocultar avatar.
- Activar/desactivar micrófono.
- Pausar/reanudar observación de pantalla.
- Activar/desactivar iniciativa autónoma.
- Indicador de estado: escuchando, pensando, hablando, observando o pausado.
- Campo de texto y envío de mensajes.

### Ajustes

- URL del servidor LLM y modelo.
- Parámetros básicos de generación.
- Motor TTS y voz seleccionada.
- Velocidad y volumen.
- Dispositivo de entrada y salida de audio.
- Frecuencia de observación.
- Aplicaciones excluidas.
- Cooldowns y frecuencia máxima de intervenciones.
- Memoria activada/desactivada.
- Inicio automático, si se implementa posteriormente.

Los ajustes deben persistir en configuración local y validarse al cargarlos. Los valores inválidos deben producir mensajes útiles y valores por defecto seguros.

---

## 15. Seguridad, privacidad y robustez

Requisitos transversales:

- No ejecutar comandos del sistema generados por el LLM.
- No permitir que el LLM cambie permisos o ajustes de privacidad.
- No enviar capturas, audio o recuerdos a servicios externos sin una función explícita y una indicación clara.
- No almacenar capturas ni audio de forma predeterminada.
- Validar datos recibidos del LLM y de archivos de configuración.
- Limitar tamaño de mensajes, colas y archivos descargados cuando sea posible.
- Manejar desconexiones y timeouts.
- Cerrar correctamente tareas asíncronas, audio y conexiones.
- Registrar errores sin volcar datos personales en logs.
- Mantener las descargas de modelos y voces separadas del código ejecutable.

---

## 16. Roadmap por fases

Cada fase debe terminar con una aplicación ejecutable y pruebas. No avanzar si la fase anterior tiene fallos estructurales importantes.

### Fase 0 — Inspección y preparación

**Objetivo:** dejar el repositorio listo sin construir funcionalidades prematuramente.

Tareas:
- Inspeccionar repositorio y entorno Python.
- Crear/ajustar `pyproject.toml`.
- Definir estructura de paquetes.
- Configurar Ruff y pytest.
- Preparar `.gitignore`.
- Crear documentación inicial de arquitectura.

Aceptación:
- El proyecto instala en entorno virtual.
- Los tests se ejecutan.
- El paquete puede importarse.
- Los datos privados y modelos no entran en Git.

### Fase 1 — Core y ciclo de vida

**Objetivo:** tener una aplicación mínima que arranca, gestiona estado y se apaga limpiamente.

Tareas:
- `Application`.
- EventBus asíncrono.
- Modelos de eventos.
- StateManager.
- Carga y validación de YAML.
- Logging.
- Scheduler básico.

Aceptación:
- Publicar y recibir eventos.
- Los errores de un handler no detienen el bus.
- La aplicación puede pausar y reanudar.
- El cierre cancela tareas y libera recursos.

### Fase 2 — LLM y conversación de texto

**Objetivo:** conversar con un modelo local desde una interfaz sencilla.

Tareas:
- Interfaz `LLMClient`.
- Adaptador HTTP para llama.cpp.
- Health check.
- ConversationManager.
- ContextBuilder.
- PromptManager.
- Streaming y cancelación.
- Panel de chat básico.

Aceptación:
- Enviar y recibir mensajes.
- Mantener contexto de la conversación.
- Mostrar streaming si está soportado.
- Gestionar servidor desconectado sin cerrar la aplicación.
- No bloquear la UI.

### Fase 3 — Personalidad y avatar

**Objetivo:** dar identidad visible al compañero.

Tareas:
- Cargar personalidad desde YAML.
- Validar metadatos de respuesta.
- EmotionManager.
- Ventana PNG transparente.
- ExpressionManager.
- Vincular estados de conversación y avatar.

Aceptación:
- Cambiar expresiones mediante eventos.
- Arrastrar y recolocar el avatar.
- Mostrar/ocultar avatar.
- El LLM no puede ordenar acciones arbitrarias a la aplicación.

### Fase 4 — Voz de salida y biblioteca de voces

**Objetivo:** permitir que el personaje hable con una voz seleccionable.

Tareas:
- Interfaz TTS.
- Primer backend TTS funcional.
- VoiceProfile y biblioteca local.
- Instalación/importación controlada de voces.
- VoicePreview con muestra y texto personalizado.
- AudioPlayer.
- Ajustes de voz.

Aceptación:
- Elegir una voz instalada.
- Probar una frase escrita.
- Reproducir la respuesta del LLM.
- Cancelar reproducción.
- Recuperarse de un motor TTS no disponible.
- Mostrar información de licencia y procedencia registrada.

### Fase 5 — Entrada de voz

**Objetivo:** poder hablar con el personaje.

Tareas:
- VAD.
- STT con faster-whisper.
- Selección de micrófono.
- Detección de fin de frase.
- Envío de transcripción al ConversationManager.
- Interrupción del TTS cuando el usuario habla.

Aceptación:
- Transcribir una frase.
- Permitir revisar o cancelar una transcripción si procede.
- No enviar audio cuando el micrófono está desactivado.
- Interrumpir la reproducción de forma fiable.
- Mantener el chat de texto operativo aunque falle el audio.

### Fase 6 — Percepción de pantalla

**Objetivo:** aportar contexto de la actividad del usuario.

Tareas:
- ScreenWatcher con MSS.
- Detección ligera de cambios.
- Detección de aplicación/ventana.
- Exclusiones.
- OCR mediante adaptador.
- ScreenAnalyzer.
- Análisis multimodal opcional y bajo demanda.
- Indicador y controles de privacidad.

Aceptación:
- Detectar cambios sin invocar el LLM constantemente.
- Pausar observación inmediatamente.
- Respetar aplicaciones excluidas.
- No guardar capturas por defecto.
- Generar resúmenes compactos y útiles.

### Fase 7 — Memoria persistente

**Objetivo:** conservar contexto útil entre sesiones.

Tareas:
- Esquema SQLite.
- Persistencia de mensajes.
- MemoryManager.
- Recuperación textual/contextual.
- Gestión de preferencias.
- UI para inspeccionar, corregir y eliminar recuerdos.

Aceptación:
- Recuperar un recuerdo después de reiniciar.
- No recuperar recuerdos irrelevantes de forma indiscriminada.
- Corregir y borrar recuerdos.
- Desactivar memoria.
- Mantener la base de datos local.

### Fase 8 — Iniciativa autónoma

**Objetivo:** que el personaje pueda reaccionar e iniciar comentarios de forma controlada.

Tareas:
- BehaviorManager.
- Clasificación de eventos relevantes.
- Reglas de prioridad.
- Cooldowns.
- Límites de frecuencia.
- Cancelación por interacción del usuario.
- Ajustes de iniciativa.

Aceptación:
- Reaccionar a eventos de pantalla relevantes.
- No comentar cada cambio menor.
- No hablar encima del usuario.
- No repetir la misma reacción continuamente.
- Desactivar iniciativa por completo.

### Fase 9 — Estabilización y distribución

**Objetivo:** convertir el prototipo en una aplicación utilizable.

Tareas:
- Pruebas de integración.
- Perfilado de CPU, RAM, VRAM y latencia.
- Gestión de errores y logs.
- Configuración inicial guiada.
- Instalador/paquete Windows.
- Documentación de usuario.
- Copia de seguridad y migración de base de datos.

Aceptación:
- Arranque y cierre fiables.
- Configuración recuperable.
- Errores comunicados de forma comprensible.
- No se pierden conversaciones por fallos normales.
- Consumo de recursos medido y documentado.

---

## 17. Pruebas y calidad

### Pruebas unitarias

- EventBus: suscripción, publicación, cancelación y errores.
- StateManager: transiciones válidas.
- Configuración: archivos ausentes, campos inválidos y valores por defecto.
- ResponseParser: JSON válido, respuesta incompleta y campos inesperados.
- BehaviorManager: prioridades, cooldowns y límites.
- VoiceLibrary: perfiles válidos, duplicados y rutas incorrectas.
- MemoryManager: guardar, recuperar, corregir y eliminar.

### Pruebas de integración

- Aplicación + servidor LLM local.
- Conversación + TTS.
- VAD + STT + conversación.
- Captura + detección de cambios + OCR.
- Memoria + reinicio.
- Avatar + cambios de estado.

### Reglas de calidad

- Type hints en interfaces y modelos importantes.
- Funciones pequeñas con responsabilidades claras.
- Evitar clases gigantes y estado global mutable.
- No ocultar excepciones con `except: pass`.
- Logging con niveles adecuados.
- Tests deterministas: los modelos externos deben poder sustituirse por mocks.
- Mantener dependencias actualizadas y justificadas.

---

## 18. Configuración inicial orientativa

`config/settings.yaml`:

```yaml
app:
  name: LocalCompanion
  log_level: INFO

llm:
  provider: llamacpp
  base_url: http://127.0.0.1:8080
  model: local-model
  timeout_seconds: 120
  temperature: 0.8

voice:
  tts_engine: piper
  active_voice_id: null
  speech_rate: 1.0
  volume: 1.0
  stt_engine: faster_whisper

perception:
  screen_observation_enabled: false
  capture_interval_seconds: 2.0
  analyze_on_significant_change: true
  save_screenshots: false
  excluded_applications: []

memory:
  enabled: true
  database_path: data/localcompanion.sqlite3
  recent_message_limit: 20

behavior:
  autonomous_actions_enabled: true
  global_cooldown_seconds: 90
  max_spontaneous_actions_per_hour: 8
```

Estos valores son un punto de partida. La observación de pantalla debe comenzar desactivada hasta que el usuario la habilite explícitamente desde la interfaz.

---

## 19. Fuentes técnicas que conviene evaluar

No descargar ni integrar automáticamente. Revisar documentación, mantenimiento, compatibilidad, licencias y requisitos antes de elegir.

- llama.cpp: https://github.com/ggml-org/llama.cpp
- faster-whisper: https://github.com/SYSTRAN/faster-whisper
- Silero VAD: https://github.com/snakers4/silero-vad
- Piper (OHF-Voice): https://github.com/OHF-Voice/piper1-gpl
- Kokoro-82M: https://huggingface.co/hexgrad/Kokoro-82M
- Modelos TTS en Hugging Face: https://huggingface.co/models?pipeline_tag=text-to-speech
- PySide6: https://doc.qt.io/qtforpython-6/
- MSS: https://python-mss.readthedocs.io/

Las licencias pueden variar entre motores, modelos y voces individuales. Registrar la licencia concreta de cada recurso utilizado; no asumir que la licencia del motor cubre todos los modelos.

---

## 20. Primera tarea que debe ejecutar el agente

**No implementar todo el proyecto en una sola operación.**

La primera tarea será:

1. Inspeccionar el repositorio actual.
2. Comparar su estado con este plan.
3. Identificar qué existe, qué falta y qué decisiones técnicas necesitan confirmación.
4. Proponer un plan de implementación para la **Fase 0 y Fase 1**.
5. Implementar únicamente Fase 0 y Fase 1, salvo que el usuario solicite expresamente otro alcance.
6. Ejecutar las pruebas y resumir:
   - Archivos creados/modificados.
   - Decisiones tomadas.
   - Pruebas ejecutadas y resultados.
   - Problemas pendientes.
   - Siguiente paso recomendado.

### Criterio final

El objetivo no es producir rápidamente muchos archivos, sino construir una base estable sobre la que se puedan añadir conversación, voz, percepción, memoria y autonomía sin tener que rehacer la arquitectura.
