# Auditoría comparativa: Horizon 0.7.7, 0.7.8 y Starling 0.9.1

Fecha de revisión: 2026-12-10.

## Alcance y fuentes exactas

- Horizon 0.7.7: `starling-client/starling@80700a6f26afe53a368032d8b28bd364f7c3e7e4` (`v0.7.7`).
- Horizon 0.7.8: `starling-client/starling@68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29` (`v0.7.8`), que es la base fijada por este port.
- La comparación GitHub entre ambos tags informa 101 commits y 160 archivos cambiados. No son 101 cambios de rendimiento: el rango incluye grandes cambios de launcher, cuentas, apariencia, HUD táctil, API de mods y correcciones de Android.
- Starling 0.9.1: release `8eb271b31629aa7941618596b70ca93fc576fcb5`. Su base actual incluye Sunrise, por lo que sus optimizaciones no son parches directamente intercambiables con Horizon 0.7.8.

## Diferencias de rendimiento confirmadas entre 0.7.7 y 0.7.8

### 1. Dibujo indirecto de secciones de terreno

En 0.7.7, `gfx.rs`:
- Si el modo de compatibilidad Android está desactivado, solicita `INDIRECT_FIRST_INSTANCE` cuando el adaptador lo anuncia.
- Activa `multi_draw` cuando el dispositivo tiene `INDIRECT_FIRST_INSTANCE` y el adaptador anuncia `INDIRECT_EXECUTION`.
- Android no solicita `MAPPABLE_PRIMARY_BUFFERS`; esa característica sigue siendo exclusiva del camino no móvil.
- El modo de batching es opt-in a través de la preferencia GPU batching: no se debe describir como habilitado para todos los teléfonos.

En 0.7.8:
- La selección de características pasa a excluir Android junto con el modo compatibilidad (`compatibility || mobile`).
- Además, `multi_draw` incluye un veto explícito `!cfg!(target_os = "android")`.
- Resultado: incluso un teléfono que soporte ambas características cae en el envío directo por sección.

En nuestro parche:
- Se conserva la preferencia opt-in de GPU batching de 0.7.7.
- Cuando el usuario habilita batching, Android puede solicitar `INDIRECT_FIRST_INSTANCE` si el adaptador lo soporta.
- El multi-draw solo se activa si también está presente `INDIRECT_EXECUTION`.
- Los demás dispositivos conservan el camino directo.
- No se solicita `MAPPABLE_PRIMARY_BUFFERS` en Android.

Esto recupera el comportamiento anterior sin forzar batching ni asumir que indirect draw siempre es más rápido. La diferencia debe medirse por GPU y driver.

### Modo de renderer predeterminado del launcher

El launcher 0.7.8 ofrece Vulkan / GPU batching, OpenGL ES / experimental y Vulkan / compatibility. Su default es Vulkan Compatibility; el juego llama a `configure_gpu(false)` al entrar en ese modo y solo activa `gpu_batching=true` cuando se elige explícitamente Vulkan / GPU batching. Nuestra rama no cambia ese default. Por eso el camino indirecto restaurado es una opción disponible y segura, no una optimización que se activa a ciegas en cada teléfono.

### 1b. Flat terrain draws

0.7.7 could use the flat terrain draw path on Android Vulkan when the GPU-batching mode was selected. 0.7.8 stopped selecting it automatically and retained direct per-page draws, because the flat path could shift chunk positions. This is separate from indirect multi-draw: the latter batches draw commands; flat draws use a different terrain layout/path. Our patch deliberately does not reactivate flat draws, because correctness (no visible chunk offset) takes priority over a possible CPU reduction.

The public maintainer explanation in issue #408 says the old launcher GPU-batching option mainly controlled how much chunk data was uploaded per frame, not a universally faster renderer. The 0.7.7 source also gates the request for `INDIRECT_FIRST_INSTANCE` through `compatibility()`, so source-level behavior affects whether indirect multi-draw is available when the adapter supports it. We record both facts and treat the real performance effect as an A/B question, not a guaranteed gain.

### 2. GPU occlusion culling

En 0.7.7, el renderer podía solicitar las características de `cull::Cull` fuera del modo compatibilidad. En 0.7.8, la condición cambió a `compatibility || mobile`, deshabilitando esa ruta en Android.

No se ha reactivado el culling antiguo de GPU de forma global. La prueba publicada de Mali-G57 que motivó esta cautela mostró que esa ruta podía perder rendimiento. Starling posterior usa un sistema distinto de GPU Culling Auto, con requisitos de compute/indirect-count y medición CPU/GPU. No son implementaciones equivalentes.

Próximo paso correcto: portar o diseñar una ruta Auto independiente, con mediciones, histéresis y fallback, no simplemente quitar el veto Android.

### 3. Presupuesto de subida de chunks

0.7.8 añade `UploadBudget::with_frame_state`:
- En Android, el presupuesto normal es como máximo 2 MiB y 2 ms cuando GPU batching está apagado.
- Con batching habilitado, el máximo es 4 MiB y 3 ms.
- Si el frame supera 22 ms, el presupuesto baja a 1 MiB y 1 ms.
- Si supera 18 ms o el usuario está interactuando, el presupuesto se reduce a la mitad.

Esto es un control adaptativo del trabajo de subida por frame, no un límite de distancia de chunks ni de resolución. Puede suavizar tirones, pero bajo carga puede hacer que los chunks pendientes tarden más en aparecer. No se debe eliminar sin medir el efecto en frame pacing y tiempo de carga del terreno.

### 4. Caché de desenfoque de menús

0.7.8 añade reutilización del resultado del desenfoque, invalidación de caché y un segundo target de menor resolución en Android (aproximadamente un tercio de ancho y alto). Reduce trabajo y memoria de los menús; no demuestra una mejora del FPS dentro del mundo. El downscale afecta solo el efecto de menú, no la resolución del mundo.

### 5. Late Sky en Android Vulkan

Los tags 0.7.7 y 0.7.8 mantienen `late_sky_on: true`; no hay una regresión de valor predeterminado entre esos dos tags. El reporte A/B de una Mali-G57 MC2 en Starling 0.9.0 midió 19.3 FPS en Vulkan Auto y 21.2 FPS con Late Sky, con GPU time de 51.0 ms frente a 46.7 ms. Por eso se retiró de nuestro parche la heurística que apagaba Late Sky en cualquier GPU cuyo nombre contuviera "Mali": era demasiado amplia y contradecía esa medición. La rama conserva el valor upstream y no clasifica todos los modelos Mali como equivalentes.

### 5. Otras áreas tocadas

El diff incluye cambios en `lod.rs`, `mesher.rs`, `streaming.rs`, `gfx.rs`, `android_runtime.rs`, `game.rs`, shaders y recursos. También incluye grandes cambios de launcher, login, documentos, skins, catálogo, controles táctiles y HUD. No se debe contar el total de commits/archivos como una regresión del motor. Cada modificación de render, meshing o streaming necesita una comparación localizada antes de atribuirle FPS.

### 6. Preferencias de culling

En 0.7.7 el parser respetaba `entityCulling` y `caveCulling` guardados. En 0.7.8 el parser Android fuerza ambos valores a `true`, incluso si el archivo guardaba `false`. Nuestra rama conserva culling de entidades activado por defecto en nuevas instalaciones, pero respeta un `false` explícito guardado por el jugador; cave culling mantiene su valor guardado. Esto evita que una actualización reescriba preferencias. El culling cambia qué se dibuja cuando algo está oculto, no la simulación ni la distancia de chunks.

## Qué aporta Starling 0.9.1 y qué conviene portar

La documentación y el código actual de Starling describen:

1. **Submit Thread**: termina, envía y presenta el frame desde un hilo dedicado. El código v0.9.1 lo habilita en Linux/Android si la preferencia está activa; el default de Graphics es activado. Pero la ruta diferida exige `surface_frame.is_none() || present_mode != Fifo`: con VSync activado, `Auto` usa FIFO, así que el gameplay normal con VSync no pasa por el hilo nuevo. Se aplica principalmente con VSync desactivado y en render offscreen. Además excluye frames con readbacks (capturas), timers GPU, frame generation, comprobaciones de error, primer frame, reconfiguración y marcadores pendientes. Las operaciones posteriores de la cola esperan a que el frame diferido se envíe, conservando el orden. La release informa aproximadamente 5% más FPS en una prueba superflat con Adreno 740 (314 frente a 299 FPS), pero advierte que puede producir stutter y ofrece un switch para apagarlo. Por tanto, no es una mejora general para nuestros perfiles Android con VSync; solo merece una prueba opt-in en equipos CPU-bound y con VSync desactivado. El coste de sincronización puede perjudicar GPUs o drivers distintos.

Como advertencia adicional, el issue público [#1326](https://github.com/starling-client/starling/issues/1326) recoge un reporte de Infinix Hot 30i (Unisoc T606, Mali-G57, Android 12) con 2–7 FPS en Starling 0.9.1 usando Full Performance. El usuario comparó favorablemente Preview 8, pero no adjuntó un diagnóstico ni una prueba controlada, así que no permite atribuir la regresión a Submit Thread ni a una función concreta. Sí confirma que no debemos extrapolar una mejora de una GPU a toda la gama móvil ni tratar un preset como prueba de rendimiento.
2. **Culling asíncrono de entidades y partículas**: evita repetir trabajo de visibilidad en el hilo principal. Los resultados ocultos solo se reutilizan si cámara, límites consultados y secciones opacas siguen siendo válidos; ante resultados viejos o pendientes se dibuja el objeto para evitar desapariciones.
3. **Cachés de block entities**: conserva modelos estáticos y buffers por sección; invalida solo las secciones afectadas.
4. **GPU Culling Auto**: construye listas de secciones en GPU, pero exige capacidades concretas y solo se mantiene activo si las mediciones muestran que mejora los frames. Una GPU lenta puede empeorar.
5. **Parallel Tick**: paraleliza fases independientes de simulación, solo cuando el número de hilos y las mediciones justifican el coste.
6. **Translucent batching**: agrupa agua, vidrio e hielo para reducir llamadas; puede consumir más VRAM y necesita indirect multi-draw. No se debe activar indiscriminadamente en 2 GiB.
7. **Shader-pack LOD culling**: no dibuja terreno lejano que el fog del shader pack oculta. Es una optimización condicionada al shader pack, no una reducción general de render distance.

Prioridad de investigación para el port:
- **Alta: instrumentación y A/B en teléfonos reales de 2 GiB.** Sin CPU/GPU frame time, 1% lows, memoria PSS/RSS y temperatura no podemos saber si el límite está en CPU, GPU o presión de memoria; cualquier optimización posterior debe compararse con el mismo mundo, recorrido, resolución, chunks y backend.
- **Media: culling asíncrono de entidades/partículas.** La implementación de Starling es conservadora y evita ocultar objetos con resultados viejos, pero sus benchmarks públicos del 2 de noviembre en Intel HD 4000 no mostraron mejora de FPS en escena normal ni en pared con mobs; solo una reducción pequeña de CPU en el caso de pared. No hay medición publicada en un móvil de 2 GiB. Antes de portarlo hay que estimar memoria del snapshot/worker y medir escenas densas en Android.
- **Media/experimental: Submit Thread.** Probarlo únicamente en modo opt-in, con VSync desactivado y evidencia de cuello de botella CPU. Con FIFO/VSync la ruta de Starling no difiere la presentación; la cifra +5% corresponde a Adreno 740 superflat y no se extrapola a GPUs de entrada.
- **Experimental: caché de block entities.** Puede reducir preparación/draw calls de modelos estáticos, pero aumenta memoria de buffers y exige invalidación correcta; no activarla globalmente en 2 GiB sin un presupuesto y pruebas de packs.
- **Experimental: GPU Culling Auto y translucent batching.** Requieren perfiles Vulkan por familia de GPU, equivalencia visual y control del uso de memoria.
- **Específica de shader packs:** LOD/fog culling solo cuando el pack declara una distancia de niebla verificable.

### 9. Trabajo que Starling limita fuera del gameplay

La release 0.9.1 también documenta tres cambios de consumo fuera de la partida: al pausar deja de dibujar el mundo detrás del menú, limita los menús sobre el mundo a 60 FPS y limita los shadow maps Android a 4096. Los dos primeros reducen GPU/temperatura mientras se navegan menús; no elevan el FPS del mundo activo. El límite de shadow maps sí puede cambiar la calidad de sombras en pantallas con resoluciones superiores, así que no lo portamos como una reducción automática de calidad.

### 8. Presión de memoria y preparación en Starling

Starling 0.9.1 también corrige límites de GPU con tamaños máximos de textura pequeños: mapas usan páginas propias y las imágenes de menús dejan de ocupar el atlas de texturas del juego. Es una mejora de compatibilidad y presión de memoria; no debe venderse como una ganancia directa de FPS del terreno. La preparación posterior reutiliza más archivos ya descargados, reduciendo trabajo de descarga/instalación y tiempo de arranque, no el tiempo de frame dentro del mundo.

### Presets que no debemos copiar

Starling también ofrece presets que combinan optimizaciones con cambios visibles: su perfil Full Performance baja la distancia de renderizado a 6 chunks, la simulación a 5 y la resolución interna a 75%, además de reducir partículas, sombras y mipmaps. Esos valores no forman parte de nuestra estrategia. Solo se investigan optimizaciones de motor que mantengan la resolución y las distancias que eligió el jugador; no se importa el preset Full Performance ni se fuerzan sus valores.

## Qué dice realmente la comparación del POCO M3

El reporte público del POCO M3 (Snapdragon 662, Adreno 610) anotó:
- 0.7.7: 65–80 FPS caminando, ~55 volando.
- 0.7.8: 55–60 FPS caminando, ~47 volando.
- El autor aclara que solo 0.7.7 tenía FPS desbloqueados; las otras versiones estaban limitadas a 60.

Por tanto, caminar no es una comparación válida de FPS máximos. La caída volando merece investigación, pero no identifica por sí sola si el límite fue CPU, GPU, streaming, temperatura o el cap de FPS. Se necesita repetir con mismo mundo, recorrido, distancia, resolución, backend, ajustes, temperatura y FPS cap; registrar CPU/GPU frame time y 1% lows.

## Restricciones de esta rama

- No bajar resolución del mundo.
- No bajar render distance ni simulation distance.
- No imponer límites arbitrarios de chunks o workers.
- No quitar efectos, texturas, mipmaps ni partículas elegidas por el usuario.
- Mantener estable el fallback directo para GPUs no compatibles.
- No afirmar que se alcanzan 60 FPS sin una prueba física repetible en el dispositivo.
- La rama estable no se modifica; esta investigación vive en `optimization/android-2gb-60fps-journeymap`.

## Fuentes

- Comparación exacta: https://github.com/starling-client/starling/compare/v0.7.7...v0.7.8
- Incidencia POCO M3 y advertencia del FPS desbloqueado: https://github.com/starling-client/starling/issues/401
- Reporte anecdótico de bajo FPS en Mali-G57 con Starling 0.9.1: https://github.com/starling-client/starling/issues/1326
- Release Starling 0.9.1 y nota de Submit Thread: https://github.com/starling-client/starling/releases/tag/v0.9.1
- Implementación de Submit Thread: https://github.com/starling-client/starling/blob/v0.9.1/crates/sunrise-client-render/src/gfx/submit.rs y https://github.com/starling-client/starling/blob/v0.9.1/crates/sunrise-client-render/src/gfx/frame/submit.rs
- Benchmarks públicos de culling: https://github.com/starling-client/starling/tree/v0.9.1/benchmarks/entity-occlusion y https://github.com/starling-client/starling/tree/v0.9.1/benchmarks/particle-culling
- Documentación actual de gráficos Starling: https://github.com/starling-client/starling/blob/starling/docs/graphics.md
