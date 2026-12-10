# Auditoría de rendimiento: Horizon 0.7.7, 0.7.8 y Starling 0.9.1

## Alcance y referencias exactas

Esta auditoría compara el código fuente, no solo los nombres de versión:

- Horizon Android **v0.7.7**: tag `v0.7.7`, commit `80700a6f26afe53a368032d8b28bd364f7c3e7e4`.
- Horizon Android **v0.7.8**: tag `v0.7.8`, commit `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`. Es la base fijada por nuestro port.
- Starling **v0.9.1**: commit `8eb271b`.

La comparación v0.7.7 → v0.7.8 contiene **101 commits y 160 archivos**. De ellos, 37 pertenecen al renderer (+5.954/-506 líneas) y 52 al cliente (+14.042/-1.710). Los cambios del cliente incluyen bastante interfaz y controles táctiles; no deben confundirse con mejoras de FPS. El renderer es el grupo que más importa para el rendimiento dentro del mundo.

Referencias:
- [Comparación completa v0.7.7...v0.7.8](https://github.com/starling-client/starling/compare/v0.7.7...v0.7.8)
- [Fuente v0.7.7](https://github.com/starling-client/starling/tree/v0.7.7)
- [Fuente v0.7.8](https://github.com/starling-client/starling/tree/v0.7.8)
- [Starling v0.9.1 y sus notas](https://github.com/starling-client/starling/releases/tag/v0.9.1)
- [Documentación de gráficos de Starling 0.9.1](https://github.com/starling-client/starling/blob/8eb271b/docs/graphics.md)

## Diferencias de rendimiento entre Horizon 0.7.7 y 0.7.8

### 1. Dibujos indirectos del terreno: regresión específica de Android

**v0.7.7**
- Solicitaba `INDIRECT_FIRST_INSTANCE` cuando no estaba activo el modo de compatibilidad.
- `multi_draw` dependía de que el dispositivo tuviera `INDIRECT_FIRST_INSTANCE` y `INDIRECT_EXECUTION`.
- No tenía una exclusión absoluta para Android.

**v0.7.8**
- La solicitud de características pasa a estar vacía cuando `compatibility || mobile`; por tanto, Android no solicita `INDIRECT_FIRST_INSTANCE`.
- Además, `multi_draw` empieza con `!cfg!(target_os = "android")`, que lo desactiva aunque el dispositivo soporte ambas capacidades.

**Consecuencia:** 0.7.8 impide esa ruta de multi-draw indirecto en Android. 0.7.7 la permitía cuando `GPU_BATCHING` desactivaba el modo de compatibilidad. En paralelo, 0.7.7 podía activar `flat` draws en Vulkan Android; 0.7.8 dejó esa ruta apagada por defecto y conserva los dibujos directos por página para evitar desplazamientos de chunks. Son dos mecanismos distintos. El fallback a draws directos puede aumentar las llamadas de dibujo enviadas por CPU; es una explicación plausible de parte de la diferencia que se notó en Adreno 610, pero no está demostrada sin A/B idéntico. No reactivamos `flat` draws porque el motivo de desactivarlos fue un error visible de desplazamiento de chunks.

**Corrección en nuestra rama:** restauramos solo la solicitud opt-in de `INDIRECT_FIRST_INSTANCE` y el `multi_draw` nativo; no reactivamos automáticamente `flat` draws ni el antiguo culling de oclusión. Si `GPU_BATCHING` está desactivado, `compatibility()` sigue siendo verdadero y el camino directo permanece activo. Si se habilita, el renderer solicita `INDIRECT_FIRST_INSTANCE` solo cuando el adaptador lo anuncia; en Android no solicita `MAPPABLE_PRIMARY_BUFFERS`. Antes de dibujar indirectamente, sigue comprobando `INDIRECT_EXECUTION`. Si falta una capacidad, se conserva el camino directo. Esta es una restauración parcial y segura del camino antiguo, no una copia completa de los presets 0.7.7.

La razón para no activarlo por defecto es empírica: en una prueba de Mali-G57, los dibujos directos rindieron 18 FPS e indirectos 17 FPS con la GPU como cuello de botella. La opción de GPU batching tampoco debe confundirse con una mejora garantizada del draw-call path: el mantenedor explicó en el issue #408 que el ajuste antiguo del launcher controlaba principalmente cuánto dato de chunks se subía por frame. Por eso la ruta indirecta queda opt-in hasta tener A/B por GPU. No se cambia resolución, detalle ni distancia de chunks.

### 2. Culling de entidades y cuevas

- **0.7.7:** `entityCulling` y `caveCulling` respetaban lo guardado por el jugador. Sus valores iniciales eran entidad=false y cuevas=true.
- **0.7.8:** el parser fuerza ambos a `true` en Android, incluso si el archivo guardaba `false`. El cambio del valor inicial de entidades es relevante; el de cuevas solo afecta a quien lo había desactivado.
- **Nuestra rama:** conserva ambos defaults de Android activados en instalaciones nuevas, pero restaura el parseo de 0.7.7 para respetar un `false` guardado explícitamente por el jugador.

El culling de entidades evita preparar/dibujar entidades que no son visibles; no cambia su simulación ni su interacción. Puede ahorrar trabajo con muchos mobs, pero la consulta de visibilidad también cuesta CPU. El culling de cuevas reduce trabajo de zonas ocultas, aunque no es gratis. Nuestro perfil mantiene ambos defaults optimizados en Android, pero no sobreescribe una preferencia guardada por el jugador. No limita resolución, chunks ni simulación.

### Culling de oclusión de chunks (no confundir con entidades)

0.7.7 permitía el antiguo `gfx/cull.rs` en Android si se habilitaban sus capacidades; 0.7.8 añadió un veto Android tanto en `gfx/cull.rs` como en la solicitud de características. Ese culling usa consultas/lecturas de oclusión y puede costar más de lo que ahorra en GPU móvil: el A/B publicado en Mali-G57 cayó a 13 FPS frente a 18 con dibujos directos. No restauramos ese algoritmo. El `GPU Culling Auto` de Starling 0.9.1 es un sistema distinto, compute-based y medido por CPU/GPU.

### 3. Workers de chunks y LOD

Los pools de muestreo y mallado de terreno lejano **ya existían en 0.7.7**; no son una novedad de 0.7.8. Las funciones de asignación de hilos se mantienen entre ambos tags:

- Con menos de 8 núcleos, el muestreo usa aproximadamente un cuarto de los núcleos, limitado entre 1 y 3.
- Con 8 o más, usa hasta la mitad, con máximo 8.
- El mallado lejano tiene su propio pool, dimensionado para dejar capacidad a los ticks y al render.

También existe `WORKER_LIMIT`, pero su valor inicial es cero: cero conserva la selección automática/manual del motor. No hay un límite universal de dos workers en el código base. Nuestro parche no impone un techo arbitrario. En móviles de pocos núcleos hay que medir la contención entre render, tick, generación y mallado; reducir workers a ciegas puede mejorar un pico y empeorar la carga de chunks.

### 4. Presupuesto de subida de meshes a GPU

- **0.7.7:** usa un presupuesto con límite de bytes y tiempo; en móvil el límite predeterminado llega a 8 MiB y el tiempo base es 2 ms, ajustable según la espera del frame.
- **0.7.8:** añade `with_frame_state`. Tiene en cuenta el tiempo del frame y si hay interacción activa, y adapta el límite de subida para evitar que una tanda de meshes bloquee el hilo de render.

**Efecto:** 0.7.8 prioriza la regularidad del frame cuando el juego ya está ocupado. El coste es que, en momentos de carga intensa, los chunks pueden terminar de subir más despacio. No reduce la distancia de renderizado ni elimina chunks. Conservamos este mecanismo adaptativo; no añadimos límites permanentes de memoria o de distancia.

### 5. Arena de buffers de terreno

Los dos tags ya tenían gestión/compactación de la arena de GPU. 0.7.8 añade páginas de reserva y `prewarm`: crea un buffer durante la carga para que la primera subida de chunks no tenga que bloquear el render creando uno con `vkCreateBuffer`. Es una mejora de picos y tirones, no un aumento directo garantizado del FPS medio. Debe conservarse.

### 6. Desenfoque de menús

0.7.8 añade caché del resultado del desenfoque y un objetivo reducido a un tercio del tamaño en Android. Reduce trabajo al abrir o mantener menús; no acelera directamente el render del mundo mientras se juega. No debe contabilizarse como mejora de FPS dentro del mundo.

### 7. Selección del backend gráfico

- **0.7.7:** el selector Android devolvía Vulkan salvo que se eligiera OpenGL.
- **0.7.8:** prefiere Vulkan con `GraphicsApi::Auto`, conservando una ruta de fallback a GLES cuando no hay adaptador Vulkan.

Auto mejora compatibilidad, especialmente en teléfonos antiguos, pero un fallback a GLES puede rendir distinto de Vulkan. En Android 64-bit con Vulkan funcional (como Adreno 610), Auto normalmente debería seguir eligiendo Vulkan; en GPU antiguas puede caer a GLES y cambiar el rendimiento. No es una explicación demostrada para el POCO M3, pero sí una diferencia real de backend que hay que registrar en el A/B. No debemos forzar Vulkan en GPUs/controladores que se bloquean.

### Regresión de compatibilidad PowerVR en 0.7.8

El issue #300 documenta cierres en Vulkan con PowerVR Rogue GE8320 en 0.7.8, mientras 0.7.7 funcionaba. Starling lo corrigió en el PR #381: detecta PowerVR Rogue antes de crear el renderer y usa GLES en modo Auto; además deja un marcador hasta que se presenta el primer frame, de modo que un crash del driver cambia a GLES en el siguiente arranque. El mismo PR empaqueta dos distancias de niebla en un `vec2` para respetar el límite de variables inter-stage de GPUs PowerVR BXM. Ya portamos esa estrategia a `scripts/patch_android_powervr.py`: fallback Auto→GLES, marcador de crash y shader BXM con test WGSL. Es una corrección de compatibilidad, no una promesa de más FPS; está pendiente de pasar la nueva compilación CI.

### 8. Otras mejoras de 0.7.8 que sí conviene conservar

- Trabajo de inicialización del renderer fuera del hilo de eventos Android: mejora el arranque y reduce riesgo de ANR.
- Cambios de presentación y actualización de recursos Vulkan para evitar esperas de cola y bloqueos.
- Culling de terreno oculto por la niebla opaca del Nether: solo cuando el fog vanilla cubre por completo las secciones, no hay shader pack ni LOD distante y no se dibuja cielo encima. No impone un máximo de chunks ni reduce el radio configurado.
- **Agrupación de caras del mesher activada por defecto en Android:** 0.7.8 calcula y reutiliza el bucket de cada quad, separa opacos/cutout cuando el orden es seguro y conserva fallback al orden antiguo si la prueba de seguridad no pasa. Puede reducir overdraw y trabajo de dibujo; añade trabajo de ordenamiento CPU, así que no garantiza más FPS en toda escena.
- **LOD por lotes:** agrupa cambios de detalle consecutivos e invalida vecinos una sola vez; evita repetir clones/escrituras y remeshes redundantes.
- **Actualizaciones del mundo con visibilidad:** `set_with_visibility` evita marcar secciones y luz como sucias cuando el cambio no es visible.
- **Arena GPU con página de reserva/prewarm:** crea una página durante la carga y la reutiliza para la primera subida de chunks; reduce el bloqueo inicial de `vkCreateBuffer`. En Android 64-bit el techo de crecimiento suave es 32 MiB por página, frente a 8 MiB en 32-bit; no es un límite de distancia ni de resolución.
- Reutilización y correcciones del mallado, con pruebas adicionales; 0.7.8 también conserva capacidad de buffers de luces para reducir asignaciones.
- Compatibilidad y rutas nuevas para materiales, shaders y postprocesado. En Android, los pipelines de shader packs se compilan en un worker y ceden brevemente entre compilaciones para que el compilador interno de Mali no bloquee el hilo de presentación; también compactan bind groups y recortan outputs al límite de attachments del dispositivo. Reduce bloqueos/errores al cargar packs, no promete más FPS vanilla.
- En Android, el muestreo RGSS de 9 taps de ciertos shader packs se sustituye por filtrado mipmapped estándar en Mali para evitar stalls de GPU; es un fallback específico de packs, no una reducción de la resolución del mundo.
- 0.7.8 incluye `experimental_leaf_culling`, apagado por defecto. Si se activa, omite hojas interiores rodeadas por hojas/bloques sólidos y seams internos, conservando una capa exterior cutout; puede reducir overdraw en copas densas, pero añade comprobaciones al mesher y puede alterar cómo se ve el follaje a través de sus huecos. No lo activamos como preset sin A/B visual y CPU.
- Herramientas de benchmark y diagnósticos para separar tiempos de CPU y GPU.

### Qué NO fue una novedad de 0.7.8

No debemos atribuirle a 0.7.8 la creación de los pools de LOD, la compactación básica de la arena, ni las cachés de tintes/capas de sprites que ya aparecen en 0.7.7. Esas funciones ya estaban en nuestra línea base antigua.


## GPU batching, compatibility y flat draws: no son lo mismo

En el runtime 0.7.7, `GPU_BATCHING` empezaba desactivado y `compatibility()` era verdadero mientras siguiera desactivado. El launcher 0.7.8 tiene tres modos y el predeterminado es `VulkanCompatibility`; solo elegir explícitamente `Vulkan / GPU batching` pasa `gpu_batching=true` al juego. Al activarlo, el código podía solicitar `INDIRECT_FIRST_INSTANCE`, permitir `multi_draw` y dejar que `flat::wanted` preparase el camino de draws planos. En 0.7.8 se introdujeron dos protecciones distintas: se vació la solicitud de features para todo Android y se añadió el veto Android a `multi_draw`; además, `flat::wanted` dejó de activarse automáticamente y el comentario del renderer explica que se preservan los draws directos por página para evitar desplazamientos de chunks. Nuestra restauración de multi-draw sigue siendo opt-in: el modo predeterminado `VulkanCompatibility` continúa en draws directos.

El issue #408 aporta una aclaración del mantenedor: el selector antiguo del launcher no era un renderer mágico más rápido; influía principalmente en cuánto trabajo de subida de chunks se permitía por frame. En 0.7.8, `UploadBudget::with_frame_state` usa en Android un máximo normal de 2 MiB/2 ms (4 MiB/3 ms con `GPU_BATCHING`); si el frame supera 22 ms baja a 1 MiB/1 ms, y si supera 18 ms o hay interacción reduce el presupuesto a la mitad. Esto intenta proteger el frame, pero puede hacer que la cola de chunks tarde más en vaciarse. No cambia la distancia de renderizado.

Por seguridad, nuestra rama no reactiva `flat` draws ni occlusion culling. El multi-draw indirecto queda opt-in y capability-gated. No debe darse por hecho que activarlo mejora el rendimiento: la prueba Mali-G57 de issue #408 midió 18 FPS directos frente a 17 indirectos y 13 FPS con el antiguo occlusion culling. En esa misma escena el GPU tardaba unos 51 ms y el CPU 9,5 ms; Late Sky bajó el GPU a unos 46,7 ms y subió el resultado de 19,3 a 21,2 FPS. Sigue muy lejos de los 16,67 ms necesarios para 60 FPS: es un caso GPU-bound, no se arregla limitando workers ni añadiendo hilos de CPU.

## Datos reales que explican por qué 0.7.7 parecía más rápido

### Reporte POCO M3 (issue #401)

El reporte público de POCO M3, Android 12, Snapdragon 662 / Adreno 610, dice que las opciones eran iguales, pero **solo 0.7.7 tenía FPS desbloqueados**. Sus promedios fueron 65–80 al caminar y 55 al volar en 0.7.7, frente a 55–60 y 47 en 0.7.8. Por tanto, caminar no es una comparación válida de rendimiento bruto: 0.7.8 estaba limitado a 60. La diferencia al volar sí queda por debajo de 60 en ambas versiones y merece una prueba A/B controlada; el issue no incluye mediciones CPU/GPU que permitan atribuirla a una función concreta y sigue abierto.

### Pruebas del informe de regresión 0.7.7 en otros dispositivos

El propio tag 0.7.7 incluye `docs/android-0.7.7-regression-review.md`. En una tablet Adreno 710, el candidato 0.7.7 midió 39,61 FPS/21,72 ms GPU en una escena quieta de 16 chunks, frente a 46,09 FPS/19,38 ms de 0.7.4; el informe advierte que no eran perfiles de compilación idénticos (ThinLTO frente a optimized-fast), por lo que no es una comparación de producción concluyente. El mismo informe hizo A/B/A/B de `static_cutout` y `settled_terrain`: en el teléfono Adreno 810 del informe, con 16 chunks y 100% 2772×1280, el FPS fue 28,48/31,69/28,54/31,90, aproximadamente +12% con ambas especializaciones. En 0.7.8 siguen activas por defecto (`static_cutout_on=true`, `settled_terrain_on=true`), así que no se perdieron al actualizar la base y no hay que reactivarlas manualmente. El mismo informe comparó la biblioteca pública exacta 0.7.4 en ese Poco (32,98 FPS/30,194 ms GPU) con el build optimized-fast actual (31,73 FPS/30,334 ms GPU): quedaron cerca, pero no eran perfiles de producción idénticos ni una prueba sostenida.

Estos datos no son una medición del POCO M3 ni deben mezclarse con ella. La conclusión válida es que 0.7.7 puede sentirse más rápida en un dispositivo/escena, pero no es una versión universalmente superior.

Referencias: [issue #401 (POCO M3)](https://github.com/starling-client/starling/issues/401), [issue #408 (A/B direct vs indirect en Mali-G57)](https://github.com/starling-client/starling/issues/408), [informe de regresión incluido en v0.7.7](https://github.com/starling-client/starling/blob/v0.7.7/docs/android-0.7.7-regression-review.md).

## Qué añadió Starling 0.9.1 sobre la base 0.7.8

Starling no se limitó a cambiar presets: añadió caminos de render y medición más sofisticados. Los beneficios y los riesgos no son iguales para un móvil de 2 GB.

| Optimización de Starling | Qué hace | Valor para nuestro port |
|---|---|---|
| Submit Thread | Termina, envía y presenta el frame en un hilo dedicado. Starling informa alrededor de +5% en una prueba superflat con Adreno 740 (314 frente a 299 FPS). | Solo se usa en condiciones concretas: superficie no-FIFO (normalmente VSync desactivado) u offscreen, y se excluye con readbacks/pases especiales. No extrapolar el +5% a Adreno 610 ni a Mali; puede causar tirones. |
| Late Sky por GPU | El pase del cielo se dibuja después del terreno opaco para aprovechar el depth test; 0.7.7 y 0.7.8 lo activan por defecto en todas las GPU Vulkan. Starling 0.9.1 usa orden normal en Mali y Late Sky en otros adaptadores. | El resultado depende del modelo/escena: issue #408 midió en una Mali-G57 21,2 FPS con Late Sky frente a 19,3 Auto y 18 direct draws, pero el test posterior del fork sobre 144 Mali encontró el orden normal ~4% mejor en mediana y 8–11% en Mali-G57. Nuestra rama ya aplica el default por GPU en `scripts/patch_android_renderer.py`; no altera el pase ni la calidad, y queda pendiente de CI. |
| Culling asíncrono de entidades | Calcula visibilidad en workers y reutiliza resultados solo si cámara, límites y secciones siguen siendo válidos. Si el resultado está pendiente o viejo, deja la entidad visible. | Prioridad alta: puede bajar trabajo de CPU sin ocultar objetos por usar resultados obsoletos. |
| Culling de partículas | Omite partículas fuera de vista, subpíxel u ocultas por terreno opaco; el modo asíncrono conserva partículas visibles mientras espera un resultado actual. | Prioridad alta/media; no debe cambiar la simulación de partículas. |
| Caché de block entities | Mantiene modelos estáticos (por ejemplo, cofres cerrados, campanas y macetas) en buffers por sección; invalida solo la sección afectada. | Es nueva frente a 0.7.8, pero `CacheOptions` deja estos cachés apagados por defecto (la caché de texto de carteles es anterior). No activarlos todos en 2 GB: medir VRAM y compatibilidad de packs. |
| GPU Culling Auto | Un pipeline compute de cuatro fases (`apply/cull/scan/scatter`) construye listas indirectas por página; usa registros de sección, readbacks asíncronos y fallback CPU. Auto prueba solo cuando el CPU parece ser el cuello de botella y conserva la ruta solo si la medición mejora. | Requiere compute, `MULTI_DRAW_INDIRECT_COUNT`, `INDIRECT_FIRST_INSTANCE` y buffers compatibles. No es el antiguo `gfx/cull.rs`; el port son miles de líneas y pruebas de equivalencia visual, no un simple toggle. En una escena Mali GPU-bound no es la prioridad. |
| Parallel Tick Auto | El código de Starling incluye el pool y el modo Auto para el servidor integrado. | **No está activo en Starling Fork 0.9.1**: `FORK_PARALLEL_TICK_ENABLED = false` por la integración del dispatch tipado de hooks. |
| Translucent batching | Agrupa agua, vidrio, hielo y otras superficies translúcidas para reducir draw calls. | No portarlo aún a móviles de 2 GB: la documentación muestra +1–15% de VRAM a distancia 32 y +5–10% a 64; los FPS publicados son de RTX 4090, no de móviles. Requiere multi-draw indirecto. |
| Frame pacing Efficient | Duerme en vez de mantener el hilo girando al final del frame y usa intervalos de presentación regulares. | Candidato de bajo riesgo: cambia el ritmo de CPU, no los píxeles. Medir latencia y frame pacing. |
| LOD de shader packs | Evita dibujar terreno lejano que el fog del shader pack oculta. | Solo afecta a packs que declaran LOD/fog; no es una optimización del terreno vanilla sin shaders. |
| Leaf culling | Quita caras de hojas interiores o simplifica su silueta. | No activarlo como optimización base: puede cambiar el aspecto de las copas y la visibilidad a través de ellas. |

Starling 0.9.0 también redujo trabajo de menús pausados, limitó la tasa de menús sobre el mundo y puso un máximo a shadow maps. Eso ayuda a temperatura y batería cuando el juego está en menús; no equivale a más FPS durante el juego activo. Starling 0.9.1 desactiva frame generation en Android porque causaba crashes: no debemos tratarlo como una optimización móvil disponible.

## Prioridad de implementación en nuestra rama

1. **P0 — Multi-draw indirecto Android Vulkan:** restaurado como opt-in de 0.7.7 en `scripts/patch_android_renderer.py`; nunca se activa por defecto. Requiere `GPU_BATCHING`, `INDIRECT_FIRST_INSTANCE` y `INDIRECT_EXECUTION`; direct draws siguen siendo el default.
2. **P0 — Late Sky por GPU:** la misma rama cambia el default a orden normal en Mali y Late Sky en otros adaptadores, siguiendo Starling 0.9.1. Es solo orden de pases, no calidad.
3. **P1 — PowerVR Rogue/BXM:** portado en `scripts/patch_android_powervr.py`; falta confirmar que el parche aplique sobre el árbol real y compile en CI.
4. **P2 — Submit Thread:** portar de forma aislada solo si la presentación no es FIFO; switch de recuperación y medición real.
5. **P3 — Culling asíncrono de entidades y partículas:** resultados obsoletos nunca deben ocultar entidades/partículas; conservar simulación e interacción.
6. **P4 — GPU Culling Auto:** portar solo después de confirmar `MULTI_DRAW_INDIRECT_COUNT`, compute y cuello de botella de CPU. No restaurar el antiguo `gfx/cull.rs`.
7. **Posponer — Cachés de block entities y Translucent batching:** primero medir VRAM en 2 GB; caches estáticos quedan off por defecto y batching translúcido puede aumentar VRAM.
8. **No aplicar como preset obligatorio:** reducción de resolución, límite de chunks, reducción de texturas, desactivar efectos, recortar hojas o imponer un techo arbitrario de workers.

## Cómo validar la afirmación de que 0.7.7 iba más rápido

La comparación anterior de 65–80 FPS en 0.7.7 contra 55–60 en 0.7.8 no demuestra por sí sola una regresión: se comparó una versión con FPS desbloqueados contra otra que se observó limitada a 60. El dato de vuelo (55 frente a 47) sí merece repetirse, pero tampoco basta sin condiciones idénticas.

Prueba A/B necesaria:
- Mismo teléfono, controlador, backend gráfico, mundo/semilla, posición, dirección de cámara y escena.
- Misma resolución elegida, distancia de renderizado, simulación, calidad, packs y mods.
- Ejecutar una ronda sin límite de FPS y otra a 60 FPS; no mezclar las dos.
- Calentar el teléfono antes de medir y registrar temperatura, RAM libre y procesos en segundo plano.
- Capturar FPS, CPU frame time, GPU frame time y percentiles p50/p95/p99 durante al menos 60 segundos, tanto quieto como caminando, volando y cargando chunks.
- Comparar 0.7.7, 0.7.8 sin parches y nuestra rama por separado.

El objetivo de 60 FPS exige que el frame se mantenga por debajo de 16,67 ms de forma sostenida. Un promedio de 60 con p95/p99 altos todavía puede sentirse entrecortado.

## Estado de la rama

Todo este trabajo corresponde a `optimization/android-2gb-60fps-journeymap`; la rama estable no se modifica. No se ha demostrado todavía 60 FPS en un dispositivo real. La compilación ARM64 del commit `33f7c3f` terminó correctamente y produjo un APK verificable. La primera compilación de los cambios de multi-draw/Late Sky/PowerVR (`48548967279`) falló antes de compilar Rust porque las inyecciones de Jade/SVC reescribieron el ancla de `game.rs`. Reorganicé la recuperación PowerVR para escribir el marcador desde `Renderer::new_with_context`, antes de abrir el dispositivo, sin depender del ancla de `game.rs`; también excluye renderizados offscreen y OpenGL ES explícito. El perfil/type-check `48551722453` terminó correctamente, incluidas las pruebas de idempotencia sobre Horizon real. Después añadí la restauración de preferencias de culling guardadas. El run `48552469486` (perfil/type-check) ya terminó correctamente: parser, idempotencia sobre Horizon real y type-check del renderer. El build ARM64 `48552469353` sigue en preparación de tablas del motor; el run anterior `48551722492` ya había pasado los tests de multi-draw, PowerVR/BXM y JourneyMap. El build actual incorpora además la corrección de preferencias de culling. No considero validado el APK hasta que termine el build, se suba el artefacto y se comprueben identidad y SHA-256. El workflow del APK tiene un grupo de concurrencia separado del chequeo de perfil.
