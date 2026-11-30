# Crash N. Sane Trilogy — Android workstream

Workstream aislado para ejecutar Crash Bandicoot N. Sane Trilogy en Android, con el Motorola Moto G20 como dispositivo objetivo.

## Base técnica elegida

**DroidPlay Core v0.8.14**, commit fijado en [`upstream.lock`](upstream.lock). Su perfil oficial para Crash NST ya incluye el lector de archivos Alchemy IGA y la traducción de 1.635 shaders. En una prueba histórica del 14-11-2026 (DroidPlay commit `4db3b789`), un Galaxy Z Fold 8 / Adreno 840 llegó a N. Sanity Beach a 30 FPS, con audio y guardado. Esa prueba es anterior a v0.8.14; la release fijada conserva el perfil, pero no vuelve a validar Crash explícitamente. No se ha demostrado terminar un nivel ni ejecutar Crash 2/3, y no existe una prueba publicada en el Moto G20.

## Objetivo

- Ejecutar Crash 1, Crash 2 y Crash 3.
- Meta inicial de 30 FPS; 45/60 FPS solo si se justifican con mediciones.
- Calidad configurable únicamente mediante opciones que el runtime/juego soporte de verdad.
- Controles táctiles y mando, audio, guardados y reanudación.
- Compilación reproducible mediante GitHub Actions.
- Mantener la ROM y las claves en el equipo del usuario.

## Dispositivo de referencia

Moto G20: Unisoc T700, Mali-G52 MP1, 4 GB RAM, Android 11/API 30, ABI arm64-v8a, Vulkan stock 1.1.131 y kernel 4.14.193. FauxVkDB publica 45/47 pruebas aprobadas en el driver stock; geometryShader y tessellationShader pasan, una prueba de timeline semaphore falla y una prueba de estrés de memoria queda inconclusa. No hay benchmark de Crash en ese dispositivo.

**Decisión:** probar primero el driver Mali de fábrica. Las builds PanVK consultadas no son un reemplazo automático: algunas pierden geometryShader/tessellationShader en G52 MC1, y el perfil Crash contiene un shader de geometría.

## Límites y seguridad

- No modificar `main` ni archivos del workstream PavoHorizon.
- Todo el trabajo Crash vive bajo `ports/crash-nst-android/`.
- No subir ROM, XCI/NSP/NCA, claves, firmware, PAK/IGZ, texturas, películas, música, shaders ni packs derivados.
- Un host compilado en CI no equivale a un APK de juego ni a una prueba en el G20.
- No prometer 30 FPS antes de medirlo.

## Documentos

- [Auditoría del runtime DroidPlay Core](docs/DROIDPLAY_CORE_BASELINE.md)
- [Plan de implementación](docs/PORTING_PLAN.md)
- [Compatibilidad pública Moto G20](docs/MOTO_G20_COMPATIBILITY.md)
- [Diseño de GitHub Actions](docs/GITHUB_ACTIONS.md)
- [Captura GLSLC sin Mac ni ADB](docs/SHADER_CAPTURE_WORKFLOW.md)

## Estado actual

La investigación y la fijación del runtime están realizadas. Se está preparando la primera compilación automatizada del host Android ARM64. Todavía no hay APK de juego ni prueba de Crash en el Moto G20.
