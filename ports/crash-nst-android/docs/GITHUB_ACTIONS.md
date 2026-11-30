# GitHub Actions — runtime host y validación local de capturas

## Objetivo
Auditar el commit fijado de DroidPlay Core y compilar el host Android ARM64 sin datos del juego. El APK con la copia legal y las capturas reales se prepara localmente; no se suben ROM, claves ni archivos derivados.

## Workflows
| Workflow | Disparador | Resultado |
|---|---|---|
| crash-plan-check.yml | cambios del workstream | Valida estructura, higiene, sintaxis y pruebas del validador ZIP |
| crash-droidplay-host-build.yml | lockfile, auditor o workflow; manual | Compila dmhost_app, nxloader y dmhost_cli desde el SHA fijado |

El host build no crea un APK de juego. Publica bibliotecas nativas ARM64 como artifact.

## Toolchain
- DroidPlay Core: f9c4792d9a86ba67381562739c069f40d037943f.
- ABI arm64-v8a; plataforma Android API 29.
- Android NDK r27.2.12479018; CMake 3.22.1; Ninja.
- Python 3.12; lz4, capstone, fonttools, mako y pyyaml.

El auditor verifica title ID, versión base, memoria, shaders, Vulkan 1.1, driver Mali y SHA upstream.

## Qué no hará Actions
- No descarga ni procesa la ROM del usuario.
- No recibe keys, firmware, NSP/XCI/NCA, PAK/IGZ, películas, música, texturas, shaders ni capturas reales.
- No declara compatibilidad del Moto G20 ni 30 FPS.
- No construye un APK vacío que parezca una release funcional.

## Flujo local
El perfil registrado de Crash requiere dos GLSLC de ejecución. No se puede evitar el requisito Mac copiando el perfil oficial y etiquetándolo como provisional: esa técnica fue auditada y descartada porque no realiza la encuesta ni deriva un perfil provisional genuino.

DroidPlay contempla perfiles provisionales genuinos y recuperación de capturas desde el teléfono, pero el comando upstream --update-shaders usa ADB. Nuestra alternativa es añadir exportación SAF. El estado y el contrato del ZIP están en docs/SAF_SHADER_EXPORT.md; la integración Android sigue pendiente.

Cuando el teléfono exporte un ZIP real, se valida y extrae localmente:
python ports/crash-nst-android/scripts/validate_glslc_export.py capture.zip --extract-to /ruta/local/glslc_capture

CI utiliza bytes sintéticos para probar el validador, nunca capturas del juego.

## Seguridad y costes
- contents: read; checkout upstream en SHA inmutable; sin secretos en jobs.
- Artifacts nativos con retención de 14 días.
- Si Actions queda bloqueado por facturación/cuotas, CMake/Ninja puede ejecutarse localmente con el NDK fijado.

## Criterio de éxito
CI verde significa que auditoría, pruebas sintéticas y/o compilación del host pasaron. No significa que SAF funcione en Android, que Crash sea jugable ni que el Moto G20 sostenga 30 FPS.
