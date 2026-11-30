# GitHub Actions — host build y validación de capturas locales

## Objetivo
Compilar y auditar el host Android ARM64 sin datos del juego. Las capturas GLSLC reales, ROM, claves y archivos extraídos se procesan localmente; no se suben a Actions.

## Workflows
- crash-plan-check.yml: estructura, higiene, sintaxis y pruebas sintéticas del validador ZIP.
- crash-droidplay-host-build.yml: host Android ARM64 desde el SHA upstream fijado. No crea una APK jugable por sí solo.

## Toolchain fijado
- DroidPlay Core: f9c4792d9a86ba67381562739c069f40d037943f.
- ABI arm64-v8a; Android API 29.
- NDK r27.2.12479018; CMake 3.22.1; Ninja.
- Python 3.12 y dependencias fijadas en el workflow.

## Crash NST: requisito especial y alternativa verificada
El perfil registrado necesita dos GLSLC generados al arrancar:
- 5bd75993ec1facc2.glslc
- 88e276f8d34c2fbc.glslc

Upstream documenta que los archivos capturados en Android son byte a byte idénticos a los capturados en Mac. El build oficial intenta crear un host Mac para obtenerlos si faltan. Por eso, el camino alternativo no es un perfil provisional: es ejecutar Crash en Android, exportar esas dos capturas reales por SAF, validarlas localmente e instalarlas en la carpeta de extracción glslc_capture/ de la versión. El siguiente build debe informar que reutiliza las capturas y no que construye el host Mac.

Estado actual: validador e importación local implementados; integración SAF en Java y prueba con capturas reales pendientes. Ver docs/SAF_SHADER_EXPORT.md.

## CI y seguridad
- CI prueba solo bytes sintéticos.
- Sin ROM, keys, firmware, NSP/XCI/NCA, PAK/IGZ, películas, texturas ni capturas reales.
- No afirmar que CI verde significa Crash jugable, SAF probado o Moto G20 compatible.
- Permisos mínimos y SHA upstream inmutable.
