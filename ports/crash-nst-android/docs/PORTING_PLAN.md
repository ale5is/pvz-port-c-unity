# Plan de portabilidad — Crash N. Sane Trilogy para Android

Fecha de revisión: 2026-11-29  
Rama: `port/crash-nst-android`  
Repositorio anfitrión: `ale5is/pvz-port-c-unity`

## 1. Objetivo

Preparar una build Android ARM64 del runtime que ya tiene soporte específico para Crash Bandicoot N. Sane Trilogy y adaptar la ruta gráfica/memoria al Motorola Moto G20 (Unisoc T700, Mali-G52 MP1, 4 GB RAM, Android 11).

Objetivos de producto:
- Ejecutar Crash 1, Crash 2 y Crash 3, validados por separado.
- 30 FPS como meta inicial, no como promesa.
- 45/60 FPS opcionales solo si el dispositivo puede sostenerlos.
- Perfiles de calidad configurables solo para parámetros que el motor permita controlar realmente.
- Controles táctiles, mandos, audio, guardado, pausa y reanudación.
- Build reproducible y releases del APK propio, sin distribuir datos del juego.

## 2. Decisión de arquitectura

### Base primaria: DroidPlay Core v0.8.14

Se fija `enjoyerofslop/droidplay-core` en el commit `f9c4792d9a86ba67381562739c069f40d037943f`. Su perfil Crash `0100D1B006744000` ya cubre el juego base 1.0.0 y documenta traducción de 1.635 shaders, lectura de archivos Alchemy IGA y ejecución hasta N. Sanity Beach.

No se va a reconstruir Alchemy, Havok, FMOD ni NVN desde cero mientras esta base siga siendo viable.

### GPU: driver stock primero

El Moto G20 tiene Android 11/API 30, Vulkan 1.1.131 y driver Mali r25p1. El runtime crea una instancia Vulkan 1.1 y contiene adaptaciones para Mali. La prueba pública del driver stock en G20 aprobó 45/47 comprobaciones; geometryShader y tessellationShader aprobaron, pero timelineSemaphore produjo un crash y una prueba de estrés de memoria quedó inconclusa.

La build actual de DroidPlay no carga `DM_VK_DRIVER` en Mali: lo ignora y usa el driver del sistema. Esto es lo correcto como primer intento; no se modifica el filtro todavía.

### PanVK: alternativa condicionada

PanVK no será incluido por defecto:
- Algunas builds G52 MC1 ganan Vulkan 1.3 y extensiones, pero dejan de anunciar geometryShader y tessellationShader.
- El perfil Crash contiene un shader de geometría.
- La build JimVulkan consultada apunta a Android API 31 y el G20 es API 30.
- El perfil G52 del proyecto panvk-kbase-android tiene diferencias entre la tabla general y la matriz de perfiles; no se debe tratar una tabla familiar como validación del Moto G20.

Solo se reabrirá PanVK si una prueba estática demuestra que el driver stock falla en una función que Crash usa y existe una build PanVK que conserve esa función, sea compatible con API 30 y pueda cargarse de forma segura en el proceso.

## 3. Hechos técnicos del perfil Crash

- Title ID: `0100D1B006744000`.
- Versión base: 1.0.0 (v0).
- Motor: Vicarious Visions Alchemy; Havok; FMOD; Bink; NVN; SDK 3.5.3.
- RomFS: 171 archivos, 5,21 GB.
- Shaders: 1.635 (1.267 pixel, 367 vertex, 1 geometry).
- 1.623 shaders provienen de los IGA dentro de `shaders_nx.pak`; 10 están en `main`; dos se compilan en runtime.
- Resolver los dos shaders GLSLC de runtime mediante el flujo provisional ya documentado: copiar el perfil oficial fuera de dm/games, compilar con DM_GAMES_DIR + DM_GAMES_FIRST=1, ejecutar el primer APK para que Android capture ambos shaders y exportar glslc_capture por USB/MTP. La build final usa DM_GLSLC_CAPTURE con el perfil registrado. Ver docs/SHADER_CAPTURE_WORKFLOW.md.
- Pool y reservas se documentan en `game.tsv`; no reducirlos arbitrariamente.

## 4. Fases de trabajo

| Fase | Trabajo | Entregable | Estimación |
|---|---|---|---:|
| 0 | Aislamiento del workstream | Rama y carpeta separadas, CI de planificación | Hecho |
| 1 | Auditoría de upstream | SHA fijado, perfil Crash y requisitos verificados | 4–8 h |
| 2 | Compatibilidad por fuentes públicas | Matriz G20 sin depender de ADB | Hecho parcialmente |
| 3 | Build del host Android ARM64 | `libdmhost_<id>.so`, `libnxloader.so`, `dmhost` | 4–10 h |
| 4 | Auditoría de shaders/runtime | Flujo de dos GLSLC runtime shaders y preparación legal local | 6–12 h |
| 5 | APK local con dump del usuario | APK privado reproducible, sin subir datos del juego | 8–16 h |
| 6 | Primer arranque y primer nivel | Crash 1 controlable, audio y guardado | 12–24 h |
| 7 | Memoria y rendimiento | Perfil de CPU/GPU/RAM y estabilidad | 16–32 h |
| 8 | Calidad y controles | Ajustes reales, touch y gamepad | 8–16 h |
| 9 | Crash 2 y Crash 3 | Evidencia por título | 16–32 h |
| 10 | Release | APK propio, hashes, notas y rollback | 6–12 h |

Rango estimado para la ruta directa, si el driver stock sirve y el flujo de shaders se resuelve: **96–182 horas**. Adaptar PanVK o el kernel/runtime puede elevarlo por encima de 200 horas. Son horas de ingeniería, no una fecha garantizada.

## 5. Acciones que comienzan ahora

### 5.1 Fijar y auditar upstream

- Guardar URL, tag y SHA en `upstream.lock`.
- Descargar el commit exacto en CI.
- Verificar que el perfil Crash exista y que sus parámetros no hayan cambiado.
- Auditar el filtro de driver: en Mali se usa el driver stock.
- Compilar el host Android ARM64 sin incluir ROM, keys ni assets.

### 5.2 Build CI sin datos propietarios

GitHub Actions hará:
- checkout de nuestro repositorio;
- checkout del commit DroidPlay fijado;
- validación de perfil;
- configuración CMake con Android API 29 y ABI arm64-v8a;
- compilación de `dmhost_app`, `nxloader` y `dmhost_cli`;
- publicación de bibliotecas y logs como artifacts.

Esto **no es todavía un APK de juego**. Es el primer artefacto compilado del runtime y permite detectar incompatibilidades de toolchain antes de preparar la copia legal.

### 5.3 Preparación local de la copia legal

- La copia, las claves y los archivos extraídos permanecen en el equipo del usuario.
- Ejecutar las herramientas oficiales de preparación contra el dump local.
- Para forzar la encuesta sin copiar ni renombrar el perfil oficial, usar un worktree desechable del SHA upstream fijado y quitar únicamente de ese worktree `dm/games/0100D1B006744000`. `DM_GAMES_DIR` vacío no oculta `dm/games`: solo añade otra ruta de búsqueda. Ejecutar primero el script oficial con `--no-push` y confirmar que crea `<title ID>_build/profile`; esa pasada no instala ni copia archivos al teléfono. Repetir desde el mismo worktree sin `--no-push` para que use el perfil provisional local e instale el juego. No tocar el checkout original.
- Si la build provisional arranca, jugar hasta que compile ambos GLSLC, exportarlos por SAF, validarlos e instalarlos en la carpeta `glslc_capture` de la extracción local. Después volver al checkout normal con el perfil oficial y comprobar que el build final reutiliza las capturas y omite la captura Mac. Si la build provisional no arranca o no genera ambos archivos, detenerse y auditar la causa. Ver `docs/SHADER_CAPTURE_WORKFLOW.md` y `docs/SAF_SHADER_EXPORT.md`.
- No subir NSP/XCI/NCA, keys, PAK, IGZ, shader packs ni capturas derivadas a GitHub.

### 5.4 Primer arranque

- Empezar con el driver stock del Moto G20.
- Confirmar que la app crea la instancia Vulkan 1.1, crea superficie/swapchain y dibuja una escena.
- Confirmar que los 1.635 shaders se traducen/compilan en el camino del driver seleccionado.
- Validar la geometría, texturas, películas, audio, guardado y reanudación.
- Mantener PanVK fuera hasta que haya una razón técnica comprobada.

## 6. Rendimiento y calidad

La prueba publicada de Crash en Adreno 840 informa 30 FPS y GPU p50 de 24,7–25,1 ms; el proceso usa 2,15–2,19 GB PSS. El G20 tiene GPU mucho más modesta y 3,4 GB informados por Android en una base pública. Notebookcheck registra 22,58 FPS en Basemark Vulkan Medium Native y 15,81 FPS en Vulkan Medium Offscreen 1080p; son pruebas sintéticas, pero confirman que 30 FPS será una meta exigente. No se debe trasladar el resultado del Fold al G20.

Para 30 FPS el frame completo debe mantenerse dentro de 33,33 ms. El tiempo de GPU no incluye toda la carga de CPU, presentación y sistema. El primer objetivo de optimización es evitar OOM y fallos de imagen; después reducir compilación de pipelines, lecturas de memoria, presión de texturas y trabajo repetido.

No hay todavía un `RENDER_SCALE` documentado para Crash. Se evaluará un perfil experimental `op_mode=handheld` para pedir el modo portátil de 720p a juegos que consultan el modo de operación; Crash no lo tiene configurado en su perfil y hay que comprobar que lo respete. Los perfiles Rendimiento/Equilibrado/Calidad/Personalizado se implementarán únicamente cuando exista un punto de control verificable para resolución, filtros u otros efectos. No se mostrará un slider que no cambie nada.

## 7. Criterios de parada

Detener la ruta directa y reabrir alternativas si:
- el driver stock no puede crear la instancia o el dispositivo;
- el juego necesita una función Vulkan no disponible y el runtime no tiene adaptación;
- el shader de geometría no puede ejecutarse;
- el pico de memoria causa cierres repetidos;
- el proceso de shaders runtime no puede resolverse sin distribuir datos propietarios.

No marcar "compatible", "jugable" ni "30 FPS" basándose solo en una compilación de CI o en un informe de otra GPU.

## 8. Estado

- [x] Rama secundaria y aislamiento.
- [x] Perfil Crash localizado en DroidPlay Core.
- [x] Commit upstream fijado.
- [x] Ficha pública del Moto G20 documentada.
- [x] Driver stock del G20 investigado con informes públicos.
- [ ] Auditoría automatizada de upstream en nuestro CI.
- [ ] Build host Android ARM64 en Actions.
- [x] Implementación del exportador SAF Android para las dos capturas GLSLC runtime.
- [x] Validador ZIP/manifest y extracción local segura con prevalidación de conflictos.
- [x] Pruebas sintéticas de cabeceras, hashes, conflictos y enlaces simbólicos.
- [ ] Compilación Java del launcher parcheado contra Android SDK 35.
- [ ] Resolución real del flujo de shaders GLSLC runtime (captura en Android y reutilización en build final).
- [ ] APK local con copia legal.
- [ ] Primer render y primer nivel.
- [ ] Memoria y rendimiento medidos.
- [ ] Crash 2 y Crash 3 validados.
