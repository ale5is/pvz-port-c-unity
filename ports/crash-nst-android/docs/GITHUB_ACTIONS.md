# GitHub Actions — runtime host y APK privado

## Objetivo

Usar Actions para validar el commit de DroidPlay Core fijado y compilar el host Android ARM64 sin datos del juego. El APK con la copia legal se prepara localmente; no se sube la ROM ni las claves.

## Workflows

| Workflow | Disparador | Resultado |
|---|---|---|
| `crash-plan-check.yml` | cambios de planificación | Valida estructura y evita archivos propietarios |
| `crash-droidplay-host-build.yml` | cambios en el lockfile, auditor o workflow; manual | Compila `dmhost_app`, `nxloader` y `dmhost_cli` desde el SHA fijado |

El host build no crea un APK de juego. Publica las bibliotecas nativas ARM64 y logs como artifact para comprobar que el código upstream y el NDK compilan juntos.

## Toolchain fijado

- DroidPlay Core: commit `f9c4792d9a86ba67381562739c069f40d037943f`.
- ABI: `arm64-v8a`.
- Plataforma Android de compilación: API 29, compatible por mínimo con el API 30 publicado del Moto G20.
- Android NDK: r27.2.12479018.
- CMake: 3.22.1.
- Generador: Ninja.
- Python: 3.12; dependencias del host `lz4`, `capstone`, `fonttools`, `mako` y `pyyaml`.

El script `scripts/audit_upstream.py` verifica title ID, versión base, perfil de memoria, shader count, Vulkan 1.1 y la condición actual de carga de drivers Mali antes de compilar.

## Qué no hará Actions

- No descarga ni procesa la ROM del usuario.
- No recibe ni almacena keys, firmware, NSP/XCI/NCA, PAK/IGZ, películas, música, texturas, shaders o capturas derivadas.
- No declara compatibilidad del Moto G20 ni 30 FPS.
- No construye un APK de juego vacío que parezca una release funcional.

## Preparación local del juego

El dump y las claves permanecen en el equipo del usuario. El flujo de DroidPlay para Crash documenta dos shaders GLSLC compilados durante la ejecución y una preparación Android basada en capturas de una build Mac. Antes de ofrecer un APK reproducible hay que resolver si el primer arranque Android puede generar y exportar esas capturas sin ADB ni subir archivos del juego.

## Costes y seguridad

- `contents: read` solamente.
- Checkout upstream en SHA inmutable.
- Sin secretos en jobs de compilación.
- Artifacts con retención de 14 días.
- El workflow pesado solo se dispara al cambiar el lockfile, el auditor o el propio workflow, además de la ejecución manual.
- Si Actions queda bloqueado por facturación/cuotas, el mismo CMake/Ninja se podrá ejecutar localmente con NDK instalado.

## Criterio de éxito

Éxito de CI significa únicamente que se compilaron los targets nativos del runtime. Para declarar un APK jugable se requiere el empaquetado local de la copia legal y evidencia separada del funcionamiento real del juego.
