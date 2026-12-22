# Guía de usuario

LocalCompanion es un compañero de escritorio para Windows 11. Funciona en el equipo. El modelo de conversación es un servidor local aparte.

## Instalación para desarrollo

Hace falta Python 3.12 o superior y uv.

```powershell
uv sync
```

Descarga el modelo con `server\install-llm.bat`. Queda en `models\llm\gemma-4-E4B_q4_0-it.gguf`. El mismo archivo baja el proyector de visión `models\llm\gemma-4-E4B-it-mmproj.gguf`. Si ya tenías el modelo, vuelve a ejecutar el `.bat` para bajar solo el proyector. Arranca el servidor como indica `server/README.md`, con esa ruta en `LOCALCOMPANION_MODEL`. La clave va en la variable `LOCALCOMPANION_LLM_API_KEY`, no en un archivo del proyecto.

```powershell
$env:LOCALCOMPANION_LLM_API_KEY = "la-misma-clave-del-servidor"
uv run python main.py
```

Para arrancar las dos cosas juntas, genera `LocalCompanion-Arrancar.exe` con `scripts/build-launcher.ps1` y ábrelo. Salen dos terminales: una del modelo y otra de la aplicación. Si aún no hay clave, el lanzador la pide y la guarda en `data/llm_api_key.txt`. «Apagar todo» cierra la aplicación y las ventanas de esas dos terminales.

## Carpeta ejecutable

Solo para uso personal. El motor de voz Piper (`piper-tts`) es GPL-3.0-or-later. No redistribuyas la carpeta generada.

```powershell
powershell -ExecutionPolicy Bypass -File scripts/build.ps1
```

El resultado queda en `dist/LocalCompanion`. Los datos, las voces, los modelos y los logs se guardan junto al ejecutable.

## Primer uso

La primera vez aparece un asistente. Puedes omitir cualquier paso:

1. Comprobar el modelo local.
2. Elegir o instalar una voz.
3. Leer el aviso del micrófono. Sigue apagado hasta que lo actives.
4. Leer la privacidad. La pantalla y la iniciativa empiezan apagadas.

## Chat

Cada mensaje del chat lleva la hora local entre corchetes, con el mismo reloj que el log. Así puedes comparar cuándo respondiste y cuándo contestó Airi.

Airi habla en un tono coloquial y juguetón. Puede ser sarcástica, y también curiosa o contenta con lo que ve. No insulta ni se queja de todo. El carácter está en `config/AIRI_SYSTEM_PROMPT.MD`.

## Privacidad

- La observación de pantalla viene desactivada.
- La iniciativa viene desactivada.
- No se guardan capturas salvo que lo actives en Exclusiones.
- Puedes excluir ejecutables para que no se capturen.
- El texto privado no se escribe en el log salvo que actives `logging.log_private_content`.

## Voz

El botón Voz lista las voces instaladas, permite probarlas e instalar una desde un archivo local o desde `rhasspy/piper-voices`. Ahí también se elige el dispositivo de salida y el de entrada. La descarga solo ocurre si aceptas la ficha y la licencia. Silencio corta el audio y deja el chat de texto.

Para tiny-voca-es, instala eSpeak NG 1.52.0 y deja `espeak-ng` en el PATH (`espeak-ng --version` debe mostrar 1.52.0). Descarga `tiny-voca-es.onnx` y `tiny-voca-es.json`. En Voz, pulsa Importar archivos, elige primero el `.onnx` y después el `.json`, y selecciona F2, M2 o ambas. Quedan como `tiny-voca-es-f2` y `tiny-voca-es-m2`. Si falta eSpeak, la vista previa muestra el error y el chat de texto sigue.

## Micrófono

El modo normal es mantener pulsado «Mantener para hablar» o F9 mientras la ventana tiene el foco. «Escucha continua» deja el micrófono abierto: cuando dejas de hablar unos 1,5 segundos, lo que dijiste se envía solo. Un ruido muy corto, una tos o un bostezo no se envían. Mientras Airi responde, deja de escuchar para no pillarse a sí misma, salvo que marques «Uso auriculares (permite interrumpir hablando)»: entonces puedes cortarla hablando. La primera activación descarga el modelo `large-v3-turbo` a `models/stt`, unos 800 MB. Espera a que termine: hasta entonces el micrófono todavía no escucha. Si la transcripción va lenta, cambia `stt.model` a `small` en `config/settings.yaml`. En el modo de pulsar, si «revisar antes de enviar» está activo, el texto aparece en el cuadro para que lo corrijas.

## Pantalla

«Observar pantalla» activa la captura periódica. Un cambio pequeño no dispara el análisis, salvo cuando han pasado `perception.force_analysis_seconds` en `config/settings.yaml` (60 por defecto; 0 lo desactiva). Con `perception.capture_active_window` se captura la ventana en primer plano; si el chat está delante, se captura el monitor y las ventanas de LocalCompanion se tapan en negro. En cada mensaje tuyo o comentario espontáneo se toma una captura y un OCR nuevos de esa ventana, junto con el nombre del proceso y el título. Si existe `config/contexts/<proceso>.md`, su texto se añade como contexto. En Discord la instrucción pide mirar solo los últimos mensajes; en un juego, ignorar el HUD estático. Durante la observación las respuestas usan `perception.observation_max_tokens` (128) para que sean cortas. La voz empieza en cuanto está lista la primera frase. Si cambias de aplicación mientras Airi prepara un comentario espontáneo, ese comentario se descarta. Mirar el chat no lo cancela. Si hablas en voz alta mientras juegas, Airi trata las exclamaciones como reacciones a lo que está pasando. La imagen no sale del equipo y no se guarda.

Para ver el avatar encima de un juego, pon el juego en ventana sin bordes. La pantalla completa exclusiva no deja ver otras ventanas encima, y la captura de ese modo suele salir en negro.

## Iniciativa

«Iniciativa» permite comentarios breves cuando la pantalla cambia de forma relevante. Si el texto casi no cambia, también puede comentar cuando han pasado `behavior.periodic_comment_seconds` (60 por defecto; 0 lo desactiva). Tras `behavior.idle_initiative_seconds` de silencio (25 por defecto; 0 lo desactiva) puede comentar lo que hay en pantalla o, si la observación está apagada, sacar un tema. Si no respondes, el selector «Sin respuesta» decide el ritmo: «espaciar» deja los dos primeros comentarios cada 25 s y luego los separa cada vez más, hasta 5 minutos; «ritmo fijo» mantiene el intervalo. Un cambio de aplicación o un mensaje tuyo vuelven al ritmo normal. La elección se guarda. Los comentarios de pantalla solo salen con la observación activa. En todos los casos la aplicación tiene que estar en reposo y no acabas de escribir, hablar o enviar un mensaje. Hay una pausa mínima entre comentarios de pantalla (`behavior.global_cooldown_seconds`, 60) y otra para no repetir la misma reacción (`behavior.event_cooldown_seconds`, 60). El máximo por hora (`behavior.max_spontaneous_actions_per_hour`) viene en 0, que significa sin tope; un número positivo lo activa. Esos valores están en `config/settings.yaml`. Un mensaje tuyo cancela el comentario en curso.

## Memoria

Memoria muestra los recuerdos. Puedes añadirlos, corregirlos, borrarlos o desactivar el guardado. «Copia de seguridad» guarda la base en `data/backups`. Al arrancar también se conserva una copia y se mantienen las cinco más recientes.

## Problemas

- LLM desconectado: arranca el servidor de `server/README.md` y comprueba el puerto 8090. No uses el puerto de AIChat.
- LLM cargando: al abrir la aplicación, la etiqueta puede decir «cargando» mientras el modelo termina de arrancar. El primer mensaje espera hasta dos minutos. Si cancelas, el mensaje queda para reintentar. Un 503 durante la carga no apaga la visión.
- Respuestas vacías o Airi callada: reinicia el servidor del modelo para que arranque con `--reasoning off`. Si `config/settings.yaml` conserva esperas antiguas, los valores nuevos de la sección Pantalla e Iniciativa no se aplican solos.
- Sin voz: instala una voz y quita Silencio. El chat de texto sigue disponible.
- Sin micrófono: revisa el dispositivo de entrada y que Windows permita el micrófono. La primera vez, espera a que el log muestre `STT listo` antes de hablar.
- La transcripción tarda o entiende mal: la primera activación baja `large-v3-turbo`. Si el equipo va justo, pon `stt.model: small` en `config/settings.yaml` y vuelve a abrir la aplicación.
- OCR vacío: instala el idioma español de OCR en Windows. El resumen conserva la aplicación y el título.
- Configuración dañada: el archivo se aparta como `.bak` y se usan valores por defecto. La ventana lo avisa.
- La base está ocupada: cierra otras copias de la aplicación y vuelve a abrirla. Las conversaciones normales no deberían perderse.
- GPU al 1%: el gráfico «3D» del Administrador de tareas no mide el trabajo del modelo, y el modelo solo usa la GPU mientras responde. Con el servidor en marcha, la memoria dedicada de la GPU debería estar cerca de 6 GB. Mientras Airi responde, `nvidia-smi` debe mostrar `llama-server`. En `logs\llm\llama-server.log` debe aparecer una línea del tipo `offloaded N/N layers to GPU`.
