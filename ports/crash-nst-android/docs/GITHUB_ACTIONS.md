# GitHub Actions — compilación y publicación

## Objetivo

Usar GitHub Actions para compilar código propio, ejecutar pruebas automatizadas y publicar APKs de diagnóstico y releases. No usar Actions para recibir ni procesar la ROM, claves, firmware o recursos extraídos del usuario.

## Separación de responsabilidades

### GitHub Actions sí hará

- Compilar Android ARM64 con Android SDK/NDK/CMake/Gradle fijados.
- Compilar componentes nativos y herramientas de diagnóstico.
- Ejecutar pruebas unitarias, validación de formatos y análisis estático.
- Construir PanVK desde fuentes upstream fijadas a un commit y un perfil G52, si las licencias y el tiempo de runner lo permiten.
- Guardar logs de compilación, hashes y APKs propios como artifacts.
- Crear GitHub Release cuando se etiquete una versión estable.

### GitHub Actions no hará

- Descargar ni almacenar ROM, XCI, NSP, NCA, firmware o claves.
- Recibir packs preparados derivados de la copia legal.
- Publicar shaders, assets, música, vídeos o datos extraídos del juego.
- Afirmar que un build pasó una prueba de dispositivo sin logs del dispositivo.

## Workflows previstos

| Workflow | Disparador | Función |
|---|---|---|
| `crash-plan-check.yml` | push/PR a rama Crash | Validar estructura y evitar archivos propietarios |
| `crash-native-build.yml` | push/PR con cambios nativos | Compilar APK ARM64 y bibliotecas |
| `crash-panvk-g52.yml` | manual o cambios PanVK | Construir/validar perfil Mali-G52 |
| `crash-tests.yml` | push/PR | Tests unitarios, formatos y shaders de prueba no propietarios |
| `crash-release.yml` | tag `crash-v*` | APK firmado, SHA-256, notas y Release |

Los workflows nuevos deben usar filtros `paths` bajo `ports/crash-nst-android/**` para que los cambios cotidianos de PavoHorizon no ejecuten compilaciones de Crash. El workflow de planificación se limita a la rama `port/crash-nst-android` y a PRs hacia `main`.

## Toolchain reproducible

- Ubuntu runner compatible con las dependencias upstream.
- JDK fijado por versión.
- Android SDK platform y build-tools fijados.
- NDK fijado por versión.
- CMake/Ninja/Meson fijados según PanVK.
- Rust toolchain fijado por `rust-toolchain.toml` o versión explícita.
- Dependencias Git fijadas por SHA, nunca por `main` móvil.
- Caché separada por SO, ABI, NDK, toolchain y hash de lockfiles.

La documentación Android recomienda NDK y CMake para compilar código nativo y enlazarlo con Gradle. GitHub distingue cachés de dependencias de artifacts: caché para acelerar dependencias/builds reutilizables; artifacts para APKs, logs y resultados de un workflow.

## Seguridad y costes

- Permisos mínimos, normalmente `contents: read` para CI.
- No imprimir secretos en logs.
- Firma de release mediante secretos protegidos solo en workflow de release.
- No usar pull_request_target para compilar código no confiable con secretos.
- Conservar hashes SHA-256 y procedencia de binarios.
- Evitar compilar Mesa completa en cada push; usar workflow manual o cuando cambien fuentes/patches.
- Si el límite de minutos o pagos de la cuenta bloquea Actions, mantener build reproducible local como alternativa y no fingir que CI se ejecutó.

## Prueba de dispositivo

El runner no reproduce el Moto G20. Para aceptación se deben adjuntar por separado:
- modelo, Android, GPU ID y driver;
- versión APK;
- PanProbe/readiness;
- logs del juego;
- FPS, frame time, RAM y temperatura;
- escena y duración exactas.

Solo entonces se puede marcar una fase como aprobada.
