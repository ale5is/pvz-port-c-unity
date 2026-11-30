# Plan integral de portabilidad — Crash N. Sane Trilogy para Android

Fecha de planificación: 2026-11-29  
Rama: `port/crash-nst-android`  
Repositorio anfitrión: `ale5is/pvz-port-c-unity`

## 1. Resultado que se busca

Crear una aplicación Android ARM64 capaz de ejecutar la copia legal del usuario de Crash Bandicoot N. Sane Trilogy. El primer dispositivo de aceptación es un Motorola Moto G20 con Unisoc T700, GPU Mali-G52 MP1 y 4 GB de RAM.

Objetivos:
- Crash 1, Crash 2 y Crash 3.
- 30 FPS como objetivo de la configuración predeterminada de rendimiento en el Moto G20.
- 45/60 FPS opcionales cuando el hardware pueda sostenerlos.
- Calidad gráfica configurable, con perfiles Rendimiento, Equilibrado, Calidad y Personalizado.
- Guardados, audio, controles táctiles y mandos.
- APK reproducible mediante GitHub Actions y publicación de APK propio en Releases.

Los 30 FPS no se pueden prometer antes de ejecutar una prueba real en el G20. El primer hito no es el menú: es renderizar y controlar un tramo jugable de Crash 1.

## 2. Decisión técnica inicial

### Ruta A — Runtime nativo Peanuts Native / nxnative

Es la ruta prioritaria porque ya existe un perfil de Crash para el runtime. El perfil identifica el juego como title ID `0100D1B006744000`, versión base 1.0.0, motor Vicarious Visions Alchemy, gráficos NVN, Havok, FMOD y Bink 2. La documentación del perfil informa una sesión de prueba en Galaxy Tab S8+ (Snapdragon 8 Gen 1 / Adreno 730), con 30 FPS de mediana en el límite de 30 y alrededor de 51.6 FPS en el límite de 60. No es una prueba del Moto G20.

### Ruta B — PanVK sobre mali_kbase

Investigar primero el controlador Android PanVK-kbase actual y el perfil `g52-v7-jm`. El proyecto documenta Mali-G52, con pruebas en G52 MC2, pero no en el Moto G20 MP1. Hay que validar:
- carga real del ICD en el proceso que ejecuta el juego;
- versión/ABI de mali_kbase y acceso a `/dev/mali0`;
- Vulkan y extensiones efectivamente expuestas;
- mapeos de memoria colocados que necesita el runtime;
- formatos de textura BC y coste de decodificación;
- shader de geometría y cualquier característica ausente en Bifrost v7;
- estabilidad después de suspensión, cambio de orientación y sesiones largas.

PanProbe 41/41 es una señal útil, pero no sustituye la prueba de memoria colocada ni la prueba del juego.

### Ruta C — Compatibilidad propia / reconstrucción parcial

Solo si A+B quedan bloqueadas:
- mantener el runtime original donde sea posible;
- adaptar las interfaces gráficas o shaders que fallen;
- estudiar IGZ, igArchive v12, PAK, Havok, audio y vídeo con herramientas específicas;
- evaluar SDL3 para una capa nativa ligera;
- evaluar Godot solo si hace falta reconstruir subsistemas de escenas/herramientas.
No se debe asumir que Crash NST Maker convierte el juego entero a un proyecto Unity/Godot. Es una herramienta de inspección, edición y exportación de recursos.

## 3. Fases, tareas, entregables y estimaciones

Las estimaciones son horas efectivas de ingeniería. No incluyen esperas por hardware, descargas, límites de GitHub Actions, revisión de upstream ni disponibilidad del usuario. Se indican rangos porque la compatibilidad Mali es incierta.

| Fase | Trabajo | Estimación |
|---|---|---:|
| 0. Aislamiento y auditoría | Revisar rama, separar directorio, registrar estado base, políticas de archivos y CI de planificación | 4–8 h |
| 1. Auditoría del Moto G20 | Recoger Android/API, ABI, GPU ID, kernel, kbase UAPI, Vulkan, RAM, almacenamiento y drivers | 4–8 h |
| 2. Auditoría del runtime | Fijar commit, estudiar requisitos Android, Vulkan, memoria, loader, shader pipeline y empaquetado | 8–16 h |
| 3. Prueba PanVK | Construir/seleccionar paquete verificable, instalar en modo aislado, ejecutar PanProbe y readiness, recopilar logs | 8–20 h |
| 4. Prueba mínima de runtime | Preparar app de diagnóstico, validar Vulkan, placed maps, formatos, presentación, input y audio | 8–20 h |
| 5. Integración del perfil Crash | Fijar el perfil y herramientas upstream, comprobar versión del dump, preparar juego en PC local y validar shaders | 8–16 h |
| 6. Primer arranque y nivel | Ejecutar splash, menú, cargar N. Sanity Beach, probar cámara, movimiento, salto, colisiones, audio y guardado | 12–24 h |
| 7. Optimización Moto G20 | Perfilado CPU/GPU, resolución dinámica, memoria, caché de shaders, texturas, frame pacing y temperatura | 20–40 h |
| 8. Calidad configurable | Perfiles, resolución, sombras, efectos, texturas, límite 30/45/60 y persistencia | 12–24 h |
| 9. Trilogía completa | Validar Crash 1, 2 y 3, niveles representativos, jefes, cinemáticas, transiciones y guardados | 20–40 h |
| 10. Controles y pulido | Táctil, mando Bluetooth, reasignación, audio, pausa, suspensión/reanudación y errores | 12–24 h |
| 11. Release | QA, pruebas prolongadas, firmas, hashes, notas, artefactos y Release | 8–16 h |

**Total estimado si la ruta nativa funciona con adaptación acotada: 124–256 horas efectivas.** Para una persona trabajando unas 20 horas semanales, equivale aproximadamente a 6–13 semanas. A 40 horas semanales, 3–7 semanas. Es un rango de planificación, no una fecha prometida.

Si hay que desarrollar una capa de compatibilidad gráfica importante, el trabajo puede crecer a 250–500 horas. Si el runtime no puede ejecutarse en el hardware y hay que reconstruir la lógica Alchemy del juego, el alcance puede superar varios meses y no hay garantía de que la fidelidad sea completa.

## 4. Detalle de ejecución por fase

### Fase 0 — Aislar el trabajo

1. Confirmar que el directorio padre contiene el proyecto PavoHorizon existente.
2. Mantener Crash bajo `ports/crash-nst-android/`.
3. No reutilizar ni modificar los workflows generales de Horizon.
4. Crear workflows Crash específicos con filtros de rama y rutas.
5. Añadir validación que rechace dumps, claves, firmware y recursos propietarios.
6. Guardar commits pequeños y reversibles.

Criterio de salida: la rama compila sus validaciones documentales sin afectar workflows ni archivos existentes de PavoHorizon.

### Fase 1 — Diagnóstico del dispositivo

Recopilar desde ADB, sin root:
- `getprop ro.build.version.sdk`
- `getprop ro.build.version.release`
- `getprop ro.product.cpu.abi`
- `getprop ro.soc.model`
- `getprop ro.hardware`
- `cat /sys/class/misc/mali0/device/gpuinfo` cuando exista y sea legible
- `cat /proc/meminfo`
- `dumpsys SurfaceFlinger`
- información Vulkan mediante PanProbe/readiness check y logs de la app.

No suponer que todos los nodos del kernel son legibles sin root. Si no lo son, usar las propiedades y diagnósticos que la app pueda obtener.

Criterio de salida: modelo exacto de GPU, Android API, driver, Vulkan, kbase y memoria documentados.

### Fase 2 — Auditar el runtime

1. Revisar el commit upstream que contiene el perfil Crash; no usar una rama móvil sin fijar SHA.
2. Leer la guía de instalación, builder, GPU drivers, readiness y troubleshooting.
3. Identificar el minSdk real y las funciones Android 13 que bloquean Android 11.
4. Identificar todas las extensiones Vulkan requeridas y cuáles son obligatorias.
5. Revisar placed memory maps y el contrato de memoria del host.
6. Identificar la etapa que compila los 1.635 shaders y las 2 capturas GLSLC.
7. Confirmar que el perfil base 1.0.0 coincide con la copia legal del usuario.
8. No modificar binarios del juego ni datos de la copia original.

Criterio de salida: lista de bloqueos y plan de adaptación con archivos y funciones concretos.

### Fase 3 — PanVK

1. Comparar el PanVK-kbase Android actual con la variante JimVulkan.
2. Elegir una versión con release, commit, perfil G52 y SHA-256 verificables.
3. Construir en GitHub Actions usando las instrucciones upstream y NDK fijado.
4. No compilar una versión universal sin entender el perfil: comenzar por `g52-v7-jm`.
5. Instalar el paquete en el teléfono mediante el mecanismo soportado por el loader.
6. Ejecutar PanProbe completo y guardar el informe.
7. Verificar que el runtime realmente carga PanVK, no el driver del sistema.
8. Probar placed memory maps, texturas BC, shader geometry y presentación.
9. Probar 10–20 minutos y recopilar log incluso si falla.

Criterio de salida: Vulkan funcional y compatible con las necesidades del runtime, no solamente un cubo de demostración.

### Fase 4 — APK de diagnóstico y runtime

1. Preparar una app Android ARM64 mínima que muestre GPU, driver, Vulkan y extensiones.
2. Crear una prueba de superficie/presentación y carga de texturas.
3. Añadir logs de memoria, errores Vulkan y tiempos por frame.
4. Adaptar el cargador del runtime solo donde exista un bloqueo demostrado.
5. Separar los cambios de compatibilidad Android 11 de los cambios de GPU.
6. Mantener una vía para volver al driver del sistema.
7. Compilar APK de diagnóstico en Actions y probarlo en el teléfono.

Criterio de salida: APK abre, identifica GPU y driver, presenta escena de prueba y no se cierra.

### Fase 5 — Perfil Crash y preparación

1. Fijar el perfil upstream de Crash por SHA.
2. Verificar title ID y versión exacta del dump.
3. Usar el builder de PC/Linux cuando sea posible para evitar la preparación pesada en el teléfono.
4. Los archivos de juego y las claves se quedan en el equipo del usuario.
5. La preparación produce el pack local; no se sube a GitHub.
6. Validar los shaders con las herramientas upstream.
7. Registrar tamaño de pack, RAM pico, tiempo de preparación y errores.

Criterio de salida: el runtime reconoce el juego y completa la preparación sin shaders faltantes ni errores de perfil.

### Fase 6 — Primer nivel jugable

Pruebas ordenadas:
1. splash y avisos legales;
2. menú principal;
3. carga de N. Sanity Beach;
4. movimiento y salto;
5. cámara y scroll;
6. colisiones, cajas y enemigos;
7. audio y música;
8. checkpoint y guardado;
9. volver al menú y reanudar.

Criterio de salida: al menos 15 minutos de juego real sin cierre, bloqueo de GPU, corrupción visual grave ni pérdida de entrada.

### Fase 7 — Rendimiento

Medir en frío y en caliente:
- FPS promedio, mediana y 1% low;
- tiempo CPU/GPU por frame;
- resolución interna;
- memoria del proceso y memoria gráfica;
- tiempo de carga y stutter de shader;
- temperatura y throttling;
- consumo energético.

Orden de optimización:
1. seleccionar perfil Low y 30 FPS;
2. bajar resolución interna antes de tocar la lógica del juego;
3. optimizar caché y compilación de shaders;
4. reducir efectos costosos si el motor permite hacerlo;
5. optimizar decodificación/almacenamiento de texturas;
6. revisar sincronización y present;
7. medir cada cambio A/B y conservar solo mejoras verificadas.

Criterio de salida propuesto: promedio cercano a 30 FPS en el tramo de referencia, sin caídas sostenidas ni sobrecalentamiento. Publicar también los resultados reales si el objetivo no se alcanza.

### Fase 8 — Opciones gráficas

Perfiles iniciales:
- Rendimiento: resolución interna baja/dinámica, sombras y efectos reducidos, objetivo 30 FPS.
- Equilibrado: resolución y efectos intermedios.
- Calidad: texturas y efectos superiores; no promete 30 FPS en G20.
- Personalizado: resolución, texturas, sombras, efectos y límite de FPS.

Los ajustes deben mapearse a opciones que el runtime y el juego realmente admitan. No añadir interruptores cosméticos que no cambien el renderizado.

### Fase 9 — Crash 2 y Crash 3

No asumir que el perfil de Crash 1 garantiza el resto:
1. comprobar archivos y diferencias de niveles;
2. verificar escenas, cinemáticas y jefes;
3. comprobar memoria y transiciones;
4. revisar shaders no vistos en Crash 1;
5. validar guardados independientes;
6. repetir pruebas de rendimiento.

### Fase 10/11 — Entrada y publicación

1. integrar controles táctiles y layout ajustable;
2. probar mandos y reasignación;
3. probar pausa, suspensión y reanudación;
4. revisar audio, orientación y escalado;
5. crear APK debug para testers;
6. crear APK release firmado con secretos de firma protegidos;
7. publicar checksum SHA-256, changelog y limitaciones conocidas;
8. no adjuntar datos del juego.

## 5. Riesgos y decisiones de parada

| Riesgo | Consecuencia | Decisión |
|---|---|---|
| Android 11 no soportado | El runtime no arranca | Medir el coste de backport antes de tocar el juego |
| PanVK no carga en kbase del G20 | No hay Vulkan compatible | Probar otra implementación o detener la ruta nativa |
| Placed maps no disponibles | Pantalla negra o juego no listo | No seguir con niveles hasta resolverlo |
| Geometry shader ausente | Pipeline inválido o render incorrecto | Probar emulación/alternativa; no ocultar el fallo |
| 4 GB de RAM insuficientes | OOM o cierres | Medir pico real y reducir overhead; si no basta, declarar incompatibilidad |
| GPU/CPU insuficientes para 30 FPS | Rendimiento por debajo del objetivo | Reducir resolución/efectos; si no alcanza, no prometer 30 |
| Dump distinto de base 1.0.0 | Perfil incorrecto | Confirmar versión y adaptar perfil legalmente |
| Acciones sin minutos o fallidas | CI no ejecuta | Priorizar workflows ligeros y conservar build local reproducible |

Regla: después de las fases 1–4 se toma una decisión Go/No-Go. No invertir en la trilogía completa antes de demostrar el primer render y la viabilidad de memoria.

## 6. Fuentes técnicas principales

- Peanuts Native: https://github.com/igawa6/peanuts-native
- Perfil Crash #623: https://github.com/igawa6/peanuts-native/pull/623
- Guía de ejecución en teléfono: https://github.com/igawa6/peanuts-native/blob/main/docs/guides/getting-started.md
- FAQ de drivers GPU: https://github.com/igawa6/peanuts-native/blob/main/peanuts/docs/FAQ.md
- PanVK Android kbase: https://github.com/zenithblue-oss/panvk-kbase-android
- PanVK Mali: https://github.com/JimVulkan/mali-panvk
- Crash NST Maker: https://kishimisu.github.io/Crash-NST-Level-Editor/
- Android NDK/CMake: https://developer.android.com/ndk/guides/cmake
- GitHub Actions cache: https://docs.github.com/en/actions/concepts/workflows-and-actions/dependency-caching
- GitHub Actions artifacts: https://docs.github.com/en/actions/concepts/workflows-and-actions/workflow-artifacts

## 7. Estado de ejecución

- [x] Rama secundaria creada.
- [x] Repositorio anfitrión identificado como proyecto PavoHorizon existente.
- [x] Workstream Crash aislado en un subdirectorio planificado.
- [x] Herramientas principales investigadas.
- [x] Riesgos Android 11, Mali y 4 GB documentados.
- [x] Estimaciones iniciales documentadas.
- [ ] Diagnóstico real del Moto G20 recibido.
- [ ] PanProbe ejecutado en Moto G20.
- [ ] Runtime readiness validado en Moto G20.
- [ ] Primer APK de diagnóstico compilado.
- [ ] Primer nivel jugable.
- [ ] Objetivo de 30 FPS medido.
- [ ] Crash 2 y Crash 3 validados.
