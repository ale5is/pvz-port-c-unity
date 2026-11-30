# Crash N. Sane Trilogy — Android workstream

Workstream aislado para ejecutar Crash Bandicoot N. Sane Trilogy en Android, con el Motorola Moto G20 como dispositivo objetivo.

## Base técnica elegida

**DroidPlay Core v0.8.14**, commit fijado en upstream.lock. Su perfil oficial para Crash NST incluye el lector de archivos Alchemy IGA y la traducción de los shaders del juego. Una prueba histórica del 14-11-2026 (DroidPlay commit 4db3b789) llegó a N. Sanity Beach en un Galaxy Z Fold 8 / Adreno 840 a 30 FPS, con audio y guardado. Esa prueba es anterior a v0.8.14; no demuestra compatibilidad con el Moto G20 ni que los tres juegos estén completos.

## Dispositivo de referencia

Moto G20: Unisoc T700, Mali-G52 MP1, 4 GB RAM, Android 11/API 30 y ABI arm64-v8a. Se priorizará el driver Vulkan de fábrica. No hay una prueba publicada de Crash NST en este modelo.

## Hallazgo sobre los shaders de ejecución

El perfil registrado de Crash requiere dos salidas GLSLC que el juego compila al arrancar. El código upstream confirma que Android puede guardarlas en el directorio de datos de la app, pero el flujo oficial de compilación del perfil registrado exige las capturas Mac. Los perfiles provisionales genuinos pueden capturar shaders en el teléfono y recuperarlos con --update-shaders, que usa ADB. Nuestro objetivo es añadir exportación SAF para evitar esa dependencia; todavía no está implementada.

Durante la auditoría se retiraron tres scripts que copiaban el perfil oficial y lo presentaban como provisional: esa copia no ejecuta la encuesta/creación de perfil que realiza DroidPlay y no demuestra que el empaquetador la trate correctamente. No se debe usar ese procedimiento.

Ver [auditoría del flujo GLSLC](docs/SHADER_CAPTURE_WORKFLOW.md) antes de intentar una build.

## Objetivo

- Ejecutar Crash 1, Crash 2 y Crash 3.
- Meta inicial de 30 FPS; 45/60 FPS solo si se justifican con mediciones.
- Calidad configurable únicamente mediante opciones que el runtime/juego soporte de verdad.
- Controles táctiles y mando, audio, guardados y reanudación.
- Compilación reproducible mediante GitHub Actions, sin ROM ni claves en CI.

## Límites y seguridad

- No modificar main ni archivos del workstream PavoHorizon.
- Todo el trabajo Crash vive bajo ports/crash-nst-android/.
- No subir ROM, XCI/NSP/NCA, claves, firmware, PAK/IGZ, texturas, películas, música, shaders ni packs derivados.
- Un host compilado en CI no equivale a un APK de juego ni a una prueba en el G20.
- No prometer 30 FPS antes de medirlo.

## Documentos

- [Auditoría del flujo de shaders GLSLC](docs/SHADER_CAPTURE_WORKFLOW.md)
- [Plan de implementación](docs/PORTING_PLAN.md)
- [Compatibilidad pública Moto G20](docs/MOTO_G20_COMPATIBILITY.md)
- [Diseño de GitHub Actions](docs/GITHUB_ACTIONS.md)

## Estado actual

Investigación y fijación del runtime realizadas. La compilación del host ARM64 está configurada en GitHub Actions, pero todavía debe comprobarse su ejecución. El flujo de shaders del perfil oficial está auditado; la exportación SAF y la APK de juego siguen pendientes. No hay una APK funcional ni una prueba de Crash en el Moto G20.