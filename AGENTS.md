# AGENTS.md — Guía para agentes

## Resumen

LocalCompanion: compañero virtual de escritorio para Windows 11, local-first (Python, monolito modular) con avatar PNG, conversación por texto y voz, observación de pantalla y comentarios autónomos controlados.

**Estado actual:** Fases 0 a 9 implementadas (chat, personalidad, avatar, voz, pantalla, memoria, iniciativa y estabilización). Falta probar el modelo, la voz, el micrófono, la observación de pantalla, la memoria y la iniciativa reales. Ver [roadmap en `.cursor/knowledge/project.md`](.cursor/knowledge/project.md).

**Fuentes:** el detalle completo está en [Plan/LocalCompanion_Plan_Maestro.md](Plan/LocalCompanion_Plan_Maestro.md). `.cursor/knowledge/` resume y enlaza; no lo sustituye.

## Cómo usar la documentación

Lee solo los documentos relevantes para la tarea:

| Tarea | Leer |
|---|---|
| Cualquier tarea: alcance, visión, fases | `.cursor/knowledge/project.md` |
| Nuevo módulo, flujo entre sistemas, EventBus, estructura | `.cursor/knowledge/architecture.md` |
| Añadir/cambiar librerías, modelos o servicios | `.cursor/knowledge/dependencies.md` |
| Decidir algo técnico o revisar por qué se hizo | `.cursor/knowledge/decisions.md` |
| Saber qué cambió recientemente | `.cursor/knowledge/changelog.md` |

## Principios no negociables (resumen; detalle en el plan, sección 1)

Local-first · monolito modular · `asyncio` · interfaces desacopladas · privacidad visible y pausable · el LLM propone y la aplicación valida y ejecuta · MVP primero.

## Mantenimiento

Al hacer cambios arquitectónicos o técnicos importantes, actualiza el documento correspondiente y registra la entrada en `changelog.md`. Cada dato vive en un solo documento; los demás enlazan.
