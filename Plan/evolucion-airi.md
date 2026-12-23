# Evolución de Airi — estado y pendientes

Seguimiento de la evolución aprobada el 2026-12-23. Este archivo sirve para retomar el trabajo si una sesión se corta.

## Hecho

- Fase 0. Auditoría. Arquitectura aprobada: paquetes dentro de `src/localcompanion/`, sin mover carpetas a la raíz.
- Fase 1. Contratos. `UserMessage` lleva plataforma, usuario, canal y tipo. La conversación usa `ai.ports` y no importa `perception`. Decisión D-044.
- Fase 2. Perfil de Carlos en `config/profiles/carlos.md`, separado de `config/AIRI_SYSTEM_PROMPT.MD`. El chat de escritorio local lo recibe como contexto del usuario. Otra plataforma no lo recibe. Decisión D-045.
- Fase 3. Memoria dinámica. Extracción prudente, categorías, deduplicado, edición y borrado. SQLite versión 2. Sin embeddings. El aprendizaje automático viene apagado; «recuerda que» sí guarda. Decisión D-046.
- Fase 4. Identidad interna en `data/users.json`. El escritorio local es `user_carlos`. Un usuario desconocido es temporal, sin memoria persistente y sin el perfil de Carlos. Discord se vincula solo con OAuth2 `identify`. El token del bot va en `data/discord_bot_token.txt`, o en `LOCALCOMPANION_DISCORD_BOT_TOKEN`. Esas rutas están en `.gitignore`. Decisión D-047.
- Fase 5. Bot de texto con `discord.py`. Si falta el token, no se conecta. En un servidor solo responde a menciones en canales de `data/discord_channels.json`. El DM queda para el propietario vinculado. La respuesta vuelve al canal de origen y no se habla en el escritorio. El historial de Discord no se mezcla con el del chat local. La memoria persistente por usuario sigue en la Fase 6. Decisión D-048.
- Fase 6. Memoria por usuario. Cada persona tiene recuerdos propios en SQLite, esquema 3. Un usuario de Discord no guarda nada hasta escribir `acepto memoria`. Puede retirar el permiso o borrar solo su memoria. El perfil y los recuerdos de Carlos no se entregan a otros, y en un canal público tampoco se usan aunque hable Carlos. Decisión D-049.
- Fase 8. El estado del avatar es `expression`, `mouth` y `speaking`. La ventana de escritorio sigue usando los mismos PNG. Discord no puede mostrar el avatar del bot por la API oficial. Decisión D-051.
- README de presentación de Airi con las 8 reacciones.
- Selector Q4/Q6/Q8 en la ventana. Guarda la elección y reinicia `llama-server` en la misma sesión. Decisión D-052.

## Pendiente

- Fase 7. Sigue bloqueada. `discord.py` 2.7.1 está instalado sin extra de voz: faltan PyNaCl y `davey`. La recepción no forma parte de `discord.py`; la extensión publicada `discord-ext-voice-recv` 0.5.2a179 es de junio de 2025 y no declara DAVE. El arreglo de recepción con DAVE sigue en un pull request abierto, y el de `davey` 0.2.0 en discord.py también. No usar forks ni parches no publicados. La voz sigue bloqueada aunque el token de texto ya pueda estar en el archivo local.

## Cómo retomar

1. Leer este archivo y `.cursor/knowledge/changelog.md`.
2. La Fase 7 sigue bloqueada. No la implementes hasta comprobar recepción de audio y DAVE. No reescribas lo que ya funciona.
3. Dejar el escritorio usable y las pruebas en verde al cerrar cada fase.
4. No implementar la voz de Discord mientras siga bloqueada.
