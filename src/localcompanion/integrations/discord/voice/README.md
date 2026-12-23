# Prueba de recepción de voz en Discord

Módulo experimental. La aplicación de escritorio no lo importa y no arranca esta prueba.

La ruta pedida era `integrations/discord/voice/`. El código vive en `src/localcompanion/integrations/discord/voice/` porque los paquetes del proyecto están bajo `src/localcompanion/` y una carpeta `discord` en la raíz de importación taparía a `discord.py`.

## Qué hace

- Entra en un canal de voz con el bot oficial.
- Recibe audio con `self_deaf=False`.
- Identifica al hablante por el ID de Discord y el SSRC. No usa biometría.
- Separa contadores por participante.
- Ignora el audio del propio bot.
- Cuenta errores de descifrado DAVE y de Opus.
- Descarta el PCM después de medir frames, bytes y pico. No escribe grabaciones.
- Se desconecta al terminar y puede volver a entrar con `--reconnect`.

No transcribe, no llama al modelo y no guarda memoria de voz.

## Entorno aislado

No instalar estas dependencias en `.venv`. El escritorio sigue sin PyNaCl, `davey` y `discord-ext-voice-recv`.

```powershell
uv venv .venv-discord-voice --python 3.12
uv pip install --python .venv-discord-voice\Scripts\python.exe -r src\localcompanion\integrations\discord\voice\requirements.txt
```

Versiones de la prueba del 2026-12-23:

| Paquete | Versión | Motivo |
|---|---|---|
| discord.py | 2.7.1 | Cliente ya usado por el bot de texto. Tiene ganchos DAVE y no recibe voz |
| PyNaCl | 1.5.0 | El extra `voice` de discord.py 2.7.1 pide `>=1.5,<1.6`. PyNaCl 1.6.2 no resuelve con ese extra |
| davey | 0.1.7 | discord.py 2.7.1 habla el protocolo de davey 0.1. La 0.2.1 añade `prepare_transition` y `execute_transition`, y 2.7.1 no las llama |
| discord-ext-voice-recv | 0.5.2a179 | Última versión publicada, 2025-06-18. Recibe RTP y no descifra DAVE |

Sin fijar versiones, `discord.py[voice]==2.7.1` junto con voice-recv resolvió `davey==0.2.1` y `PyNaCl==1.5.0`. Esa combinación importa, pero no es la de esta prueba.

## DAVE

La versión publicada de voice-recv entrega a Opus la carga que solo quitó el cifrado de transporte. Con DAVE activo esa carga sigue cifrada de extremo a extremo.

El pull request 54 de voice-recv sigue abierto y no está publicado. Su último contenido descifra con `dave_session.decrypt` antes de Opus. Esta prueba no instala ese parche. Hace el mismo descifrado en `dave_bridge.py` y `sink.py`, después de que voice-recv entregue Opus de transporte.

discord.py 2.7.1 no expone la sesión DAVE en una API pública. El puente lee `VoiceClient._connection.dave_session` y, si el sink no trae usuario, `VoiceRecvClient._get_id_from_ssrc`. Esos accesos quedan solo en `dave_bridge.py`.

Si la sesión DAVE está lista y el descifrado falla, la trama se cuenta como error y no se pasa a Opus.

## Consentimiento y ejecución

Hay que avisar a quienes estén en el canal y obtener su consentimiento. Sin `--consent` la prueba no conecta.

El bot de texto y esta prueba usan el mismo token. Si el escritorio tiene Discord activo, una segunda sesión puede desplazar al bot de texto. Apaga «Discord activo» antes de la prueba, o ejecútala cuando el escritorio esté cerrado.

```powershell
$env:PYTHONPATH = "src"
.\.venv-discord-voice\Scripts\python.exe -m localcompanion.integrations.discord.voice --channel-id ID_DEL_CANAL --seconds 20 --consent
```

Para probar la reconexión, añade `--reconnect`. El token se lee de `data/discord_bot_token.txt` o de `LOCALCOMPANION_DISCORD_BOT_TOKEN` y no se imprime.

La salida muestra IDs de Discord, SSRC, frames, bytes de PCM ya descartado, pico y errores. No muestra audio.

## Límites

- La recepción en un canal real no queda validada hasta que alguien hable con consentimiento y la salida muestre su ID y frames con PCM.
- voice-recv publicado registra la clave de sesión si su logger está en DEBUG. La prueba deja ese logger en INFO.
- Un fallo no capturado dentro de `sink.write` detiene el lector de voice-recv. El sink de la prueba captura esos fallos.
- davey 0.2.1 con discord.py 2.7.1 queda fuera hasta que exista una versión de discord.py que active las transiciones nuevas.
- Pycord 2.8.1 documenta que la grabación puede fallar con DAVE. El arreglo de recepción está fusionado en master y no forma parte de esa versión publicada.
- nextcord 3.2.0 prepara DAVE para enviar y deja escrito que el descifrado no está soportado.
- STT, respuestas y memoria de voz esperan a validar la recepción.
