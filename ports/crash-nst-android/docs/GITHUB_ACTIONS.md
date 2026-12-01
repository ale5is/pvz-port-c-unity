# GitHub Actions — host build y validación de capturas locales

## Objetivo
Compilar y auditar el host Android ARM64 sin datos del juego. Las capturas GLSLC reales, ROM, claves y archivos extraídos se procesan localmente; no se suben a Actions.

## Workflows
- crash-plan-check.yml: estructura, higiene, sintaxis y pruebas sintéticas del validador ZIP; además prepara Java 17 + Android SDK 35, descarga el commit DroidPlay fijado, aplica el patcher protegido y compila todos los fuentes Java Android.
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

Upstream documenta que los archivos capturados en Android son byte a byte idénticos a los capturados en Mac. El build oficial intenta crear un host Mac para obtenerlos si faltan. Para el primer arranque se necesita un perfil provisional genuino generado por la encuesta oficial en un worktree temporal donde el perfil Crash registrado no esté presente; esto solo sirve para arrancar y capturar. Luego se exportan esas dos capturas reales por SAF, se validan localmente y se instalan en la carpeta de extracción glslc_capture/ de la versión. La build final se hace desde el checkout normal con el perfil Crash registrado y debe informar que reutiliza las capturas, no que construye el host Mac. La carpeta oficial nunca se modifica. Ver docs/SHADER_CAPTURE_WORKFLOW.md.

Estado actual: validador e importación local implementados; exportador SAF y patcher escritos; job de compilación Java agregado pero aún sin resultado CI confirmado; prueba SAF con capturas reales, APK y compatibilidad en Moto G20 siguen pendientes. Ver docs/SAF_SHADER_EXPORT.md.

## CI y seguridad
- CI prueba solo bytes sintéticos.
- Sin ROM, keys, firmware, NSP/XCI/NCA, PAK/IGZ, películas, texturas ni capturas reales.
- No afirmar que CI verde significa Crash jugable, SAF probado o Moto G20 compatible.
- Permisos mínimos y SHA upstream inmutable.
