# Front end de tiny-voca (copia)

Copia sin modificar del front end de texto de tiny-voca, usado por
`TinyVocaEngine` para convertir español en fonemas. No incluye el modelo ni
PyTorch.

- Origen: https://github.com/stdevMac/tiny-voca
- Commit: `a4bf2bd979fc40b1bd7e34e13c0164db627d14ec` (2026-11-17)
- Licencia del código: Apache-2.0. El texto está en `LICENSE`.
- Archivos copiados, con las mismas rutas relativas que en el repositorio:
  - `src/tiny_voca/text.py`
  - `src/tiny_voca/numbers_es.py`
  - `src/tiny_voca/languages/__init__.py`
  - `src/tiny_voca/languages/spanish.py`
  - `src/tiny_voca/languages/english.py`

`numbers_es.py` y `languages/english.py` no los usa la síntesis en español.
Se copian porque el plan de la copia los incluye y para no alterar los
módulos que sí se importan.

Único cambio respecto al original: `languages/__init__.py` importa los
perfiles desde `localcompanion.voice.engines.tiny_voca_frontend.languages`
en lugar de `tiny_voca.languages`. El inventario, las reglas y el
fingerprint no cambian.

La pronunciación la produce eSpeak NG 1.52.0, un programa externo con
licencia GPL-3.0. Este paquete lo ejecuta y lee su salida; no contiene ni
enlaza código de eSpeak NG. La aplicación no lo instala ni lo empaqueta.

El modelo `tiny-voca-es` espera el fingerprint
`54572700c27c1563f4a58567cd3ec1b8b26e14b77ec670bf912b612b9e7623fa`.
Si se actualiza esta copia, hay que comprobar que `text.frontend_fingerprint()`
sigue devolviendo ese valor.
