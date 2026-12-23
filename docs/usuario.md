# Guía de usuario

LocalCompanion es un compañero de escritorio para Windows 11. Funciona en el equipo. El modelo de conversación es un servidor local aparte.

## Instalación para desarrollo

Hace falta Python 3.12 o superior y uv.

```powershell
uv sync
```

Descarga el modelo con `server\install-llm.bat` (Q4_0, por defecto), `server\install-llm-q6.bat` (Q6_K) o `server\install-llm-q8.bat` (Q8_0): más calidad implica más VRAM/RAM. Los archivos quedan en `models\llm\gemma-4-E4B_q4_0-it.gguf`, `models\llm\google_gemma-4-E4B-it-Q6_K.gguf` y `models\llm\gemma-4-E4B-it-Q8_0.gguf`, respectivamente. Cualquiera de los tres baja el proyector de visión `models\llm\gemma-4-E4B-it-mmproj.gguf` si aún no está. Si ya tenías el modelo, vuelve a ejecutar el `.bat` para bajar solo el proyector. Arranca el servidor como indica `server/README.md`. En la ventana, el selector Modelo cambia entre los que estén descargados, guarda la elección en `data/model_choice.json` y reinicia el servidor. El lanzador usa esa elección, salvo que `LOCALCOMPANION_MODEL` esté definida. La clave va en la variable `LOCALCOMPANION_LLM_API_KEY`, no en un archivo del proyecto.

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

El perfil de Carlos está aparte, en `config/profiles/carlos.md`. Se puede editar a mano. Airi lo usa en el chat de este equipo para adaptar ejemplos y explicaciones. No forma parte de su personalidad.

## Discord

El botón Discord vincula tu cuenta. La casilla «Discord activo» enciende o apaga el bot. Al apagarla, el bot se desconecta y deja de responder. La elección se guarda y se mantiene al volver a abrir la aplicación. El bot de texto se conecta solo si la casilla está activa y ya hay token. Si el token todavía no existe, el chat de este equipo sigue igual.

Al abrir la aplicación se crean, si no existen, estos archivos dentro de `data/`. Esa carpeta no entra en Git:

- `data/discord_bot_token.txt`: el token del bot, en una sola línea y sin comillas. También vale la variable `LOCALCOMPANION_DISCORD_BOT_TOKEN`. Después hay que volver a abrir la aplicación.
- `data/discord_client_id.txt`: Client ID de la aplicación de Discord, para vincular la cuenta. Está en el portal de desarrolladores, en la aplicación del bot, pestaña OAuth2. También aparece como Application ID en General Information. El ID de tu cuenta de Discord no vale aquí: si se guarda ese número, Discord muestra «aplicación desconocida». También vale `LOCALCOMPANION_DISCORD_CLIENT_ID`.
- `data/discord_client_secret.txt`: solo si esa aplicación pide Client Secret. También vale `LOCALCOMPANION_DISCORD_CLIENT_SECRET`.
- `data/discord_channels.json`: lista de canales autorizados. Mientras `channel_ids` esté vacío, el bot no responde en ningún servidor.

En el portal de Discord hay que activar el intent de contenido de mensajes. Si ese intent está apagado, el bot se desconecta al arrancar y el chat de este equipo sigue. No pegues el token en el chat ni en un archivo del repositorio. La vinculación abre Discord con el permiso `identify` y guarda el ID de la cuenta solo si Discord confirma que es tuya. No se acepta un ID escrito a mano. En el portal de Discord, la redirección tiene que ser `http://127.0.0.1:8765/callback`.

En un canal autorizado, Airi responde solo si la mencionan, y contesta en ese mismo canal. Por mensaje directo solo habla contigo, y solo si tu cuenta ya está vinculada. Esas respuestas no salen por los altavoces ni se mezclan con el chat de este equipo.

Un usuario de Discord no recibe el perfil de Carlos ni sus recuerdos. Hasta que escriba `acepto memoria`, Airi puede contestarle, pero no guarda nada suyo. Después, su memoria queda aparte. `no guardes mi memoria` deja de guardar, y `borra mi memoria` elimina solo lo de esa persona. En un canal público, aunque hables tú, Airi no usa tu perfil ni tus recuerdos privados, porque la respuesta la puede leer cualquiera. En tu mensaje directo sí puede usarlos.

El avatar de Airi se ve en la ventana de este equipo. La API oficial de Discord no permite que un bot muestre su avatar, ni en el chat ni en una llamada. La voz de Discord tampoco está activa.

## Privacidad

- La observación de pantalla viene desactivada.
- La iniciativa viene desactivada.
- No se guardan capturas salvo que lo actives en Exclusiones.
- Puedes excluir ejecutables para que no se capturen.
- El texto privado no se escribe en el log salvo que actives `logging.log_private_content`.
- Lo que hace el bot de Discord queda en `logs/discord/discord.log`. Ahí se ve si se conectó, si ignoró un mensaje y por qué, y si llegó a responder. El token no aparece.

## Voz

El botón Voz lista las voces instaladas, permite probarlas e instalar una desde un archivo local o desde `rhasspy/piper-voices`. Ahí también se elige el dispositivo de salida y el de entrada. La descarga solo ocurre si aceptas la ficha y la licencia. Silencio corta el audio y deja el chat de texto.

Para tiny-voca-es, instala eSpeak NG 1.52.0 y deja `espeak-ng` en el PATH (`espeak-ng --version` debe mostrar 1.52.0). Descarga `tiny-voca-es.onnx` y `tiny-voca-es.json`. En Voz, pulsa Importar archivos, elige primero el `.onnx` y después el `.json`, y selecciona F2, M2 o ambas. Quedan como `tiny-voca-es-f2` y `tiny-voca-es-m2`. Si falta eSpeak, la vista previa muestra el error y el chat de texto sigue.

## Micrófono

El modo normal es mantener pulsado «Mantener para hablar» o F9 mientras la ventana tiene el foco. «Escucha continua» deja el micrófono abierto: cuando dejas de hablar unos 1,5 segundos, lo que dijiste se envía solo. Un ruido muy corto, una tos o un bostezo no se envían. Mientras Airi responde, deja de escuchar para no pillarse a sí misma, salvo que marques «Uso auriculares (permite interrumpir hablando)»: entonces puedes cortarla hablando. La primera activación descarga el modelo `large-v3-turbo` a `models/stt`, unos 800 MB. Espera a que termine: hasta entonces el micrófono todavía no escucha. Si la transcripción va lenta, cambia `stt.model` a `small` en `config/settings.yaml`. En el modo de pulsar, si «revisar antes de enviar» está activo, el texto aparece en el cuadro para que lo corrijas.

## Pantalla

«Observar pantalla» activa la captura periódica. Un cambio pequeño no dispara el análisis, salvo cuando han pasado `perception.force_analysis_seconds` en `config/settings.yaml` (60 por defecto; 0 lo desactiva). Con `perception.capture_active_window` se captura la ventana en primer plano; si el chat está delante, se captura el monitor y las ventanas de LocalCompanion se tapan en negro. En cada mensaje tuyo o comentario espontáneo se toma una captura y un OCR nuevos de esa ventana, junto con el nombre del proceso y el título. Con esa captura se envía también un retrato de Airi, delante de la pantalla, para que se reconozca solo si aparece ese mismo dibujo, por ejemplo en un avatar de Discord. Un personaje parecido no cuenta como ella. Si existe `config/contexts/<proceso>.md`, su texto se añade como contexto. En Discord la instrucción pide mirar solo los últimos mensajes; en un juego, ignorar el HUD estático. Durante la observación las respuestas usan `perception.observation_max_tokens` (128) para que sean cortas. La voz empieza en cuanto está lista la primera frase. Si cambias de aplicación mientras Airi prepara un comentario espontáneo, ese comentario se descarta. Mirar el chat, el escritorio o pasar con Alt+Tab no lo cancela. Si hablas en voz alta mientras juegas, Airi trata las exclamaciones como reacciones a lo que está pasando. La imagen no sale del equipo y no se guarda.

Para ver el avatar encima de un juego, pon el juego en ventana sin bordes. La pantalla completa exclusiva no deja ver otras ventanas encima, y la captura de ese modo suele salir en negro.

## Iniciativa

«Iniciativa» permite comentarios breves cuando la pantalla cambia de forma relevante. Si el texto casi no cambia, también puede comentar cuando han pasado `behavior.periodic_comment_seconds` (60 por defecto; 0 lo desactiva). Tras `behavior.idle_initiative_seconds` de silencio (25 por defecto; 0 lo desactiva) puede comentar lo que hay en pantalla o, si la observación está apagada, sacar un tema. Si no respondes, el selector «Sin respuesta» decide el ritmo: «espaciar» deja los dos primeros comentarios cada 25 s y luego los separa cada vez más, hasta 5 minutos; «ritmo fijo» mantiene el intervalo. Un cambio de aplicación o un mensaje tuyo vuelven al ritmo normal. La elección se guarda. Los comentarios de pantalla solo salen con la observación activa. En todos los casos la aplicación tiene que estar en reposo y no acabas de escribir, hablar o enviar un mensaje. Hay una pausa mínima entre comentarios de pantalla (`behavior.global_cooldown_seconds`, 60) y otra para no repetir la misma reacción (`behavior.event_cooldown_seconds`, 60). El máximo por hora (`behavior.max_spontaneous_actions_per_hour`) viene en 0, que significa sin tope; un número positivo lo activa. Esos valores están en `config/settings.yaml`. Un mensaje tuyo cancela el comentario en curso.

## Memoria

Memoria muestra los recuerdos, con su categoría. Puedes añadirlos, corregirlos, borrarlos o desactivar el guardado. «Aprender recuerdos de lo que digo» viene apagado: entonces solo se guardan los recuerdos que pidas con «recuerda que», «no olvides» o «acuérdate», o los que escribas en esa ventana. Una opinión de un momento, como «hoy me gusta», no se guarda. Si activas el aprendizaje, también puede guardar un proyecto, un interés, una preferencia estable o una decisión, sin repetir el mismo dato. «Copia de seguridad» guarda la base en `data/backups`. Al arrancar también se conserva una copia y se mantienen las cinco más recientes.

## Problemas

- Discord no responde: mira `logs/discord/discord.log`. Si el canal no está en `data/discord_channels.json`, el motivo es `channel_not_allowed`. Si no mencionas al bot, el motivo es `no_mention`.
- LLM desconectado: arranca el servidor de `server/README.md` y comprueba el puerto 8090. No uses el puerto de AIChat.
- LLM cargando: al abrir la aplicación, la etiqueta puede decir «cargando» mientras el modelo termina de arrancar. El primer mensaje espera hasta dos minutos. Si cancelas, el mensaje queda para reintentar. Un 503 durante la carga no apaga la visión.
- Respuestas vacías o Airi callada: reinicia el servidor del modelo para que arranque con `--reasoning off`. Si `config/settings.yaml` conserva esperas antiguas, los valores nuevos de la sección Pantalla e Iniciativa no se aplican solos.
- Sin voz: instala una voz y quita Silencio. El chat de texto sigue disponible.
- Sin micrófono: revisa el dispositivo de entrada y que Windows permita el micrófono. La primera vez, espera a que el log muestre `STT listo` antes de hablar.
- La transcripción tarda o entiende mal: la primera activación baja `large-v3-turbo`. Si el equipo va justo, pon `stt.model: small` en `config/settings.yaml` y vuelve a abrir la aplicación.
- OCR vacío: instala el idioma español de OCR en Windows. El resumen conserva la aplicación y el título.
- Configuración dañada: el archivo se aparta como `.bak` y se usan valores por defecto. La ventana lo avisa.
- La base está ocupada: cierra otras copias de la aplicación y vuelve a abrirla. Las conversaciones normales no deberían perderse.
- GPU al 1%: el gráfico «3D» del Administrador de tareas no mide el trabajo del modelo, y el modelo solo usa la GPU mientras responde. Con el servidor en marcha, la memoria dedicada de la GPU debería estar cerca de 6 GB. Mientras Airi responde, `nvidia-smi` debe mostrar `llama-server`. En `logs\llm\llama-server.log` debe aparecer una línea del tipo `offloaded N/N layers to GPU`. El log de la aplicación ya anota esa GPU al arrancar, cada minuto y al cerrar, y la línea `LLM stream` dice cuánto tardó el primer fragmento.
- El juego deja la GPU al 100% y Airi tarda mucho: si hay un juego abierto y la GPU sigue así unos segundos, Airi pasa el modelo a la CPU y lo avisa en el chat. Durante ese reinicio no responde. Cuando la GPU se libera, vuelve a poner el modelo en la GPU. Mientras el modelo sigue en la GPU y la tarjeta está saturada, no lanza comentarios espontáneos. Se puede desactivar con `llm.game_cpu_fallback: false` en `config/settings.yaml`.
