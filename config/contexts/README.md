# Fichas de contexto

Archivos opcionales `config/contexts/<proceso>.md`. El nombre es el ejecutable en minúsculas y sin `.exe`: `discord.md` para `Discord.exe`.

La primera línea puede ser `kind: game`, `kind: chat` o `kind: other`. El resto se inyecta como contexto cuando esa aplicación está en primer plano.

No pongas secretos. Si el archivo no existe, Airi usa solo la ventana, el OCR y la imagen.
