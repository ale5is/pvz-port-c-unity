# Auditoría del runtime base: DroidPlay Core

Fecha de auditoría: 2026-11-29

## Versión fijada

- Proyecto: [enjoyerofslop/droidplay-core](https://github.com/enjoyerofslop/droidplay-core)
- Release: **v0.8.14**
- Commit fijado: `f9c4792d9a86ba67381562739c069f40d037943f`
- Perfil: `dm/games/0100D1B006744000/`
- Title ID: `0100D1B006744000`
- Versión base documentada: **1.0.0 (v0)**
- Motor: Vicarious Visions Alchemy; Havok; FMOD; Bink; NVN; SDK 3.5.3.

No se seguirá la rama móvil `main` de upstream para compilar. El commit fijado se cambia solo después de auditar sus diferencias y actualizar las pruebas.

## Qué está hecho para Crash NST

El perfil oficial ya contiene:

- Los tres juegos en la pantalla de selección: Crash Bandicoot, Crash Bandicoot 2, Crash Bandicoot: Warped y el contenido Stormy Ascent.
- Lectura de los archivos Alchemy IGA dentro de los PAK.
- Perfil de memoria y módulos del juego.
- División de shaders de los archivos IGA.
- Traducción documentada de **1.635 shaders** para Vulkan: 1.267 pixel, 367 vertex y 1 geometry.
- Captura de dos shaders GLSLC que el juego compila en tiempo de ejecución.

El RomFS documentado tiene 171 archivos y 5,21 GB: 166 archivos IGA `.pak`, dos películas Bink y tres archivos auxiliares.

## Alcance real de la prueba publicada

La prueba específica de Crash fue realizada el **14-11-2026** sobre DroidPlay Core `main` en el commit `4db3b789`, antes de la release v0.8.14. El commit que fijamos (`f9c4792d9a86ba67381562739c069f40d037943f`, v0.8.14, 25-11-2026) conserva el perfil, pero sus notas de release no dicen que Crash se haya vuelto a probar de forma específica. Por eso el primer build con v0.8.14 debe considerarse una revalidación, no asumir que la prueba histórica cubre automáticamente el nuevo commit.

En un Samsung Galaxy Z Fold 8 con Snapdragon 8 Elite Gen 5 / Adreno 840, Android 17 y Vulkan 1.4, el autor documenta:

- Arranque, avisos, bumper de Activision e introducción de Vicarious Visions.
- Pantalla de título, licencia y selección de juego.
- Inicio de Crash 1 y llegada a N. Sanity Beach.
- Movimiento, giro, romper una caja, salto, perder una vida, reiniciar y abrir pausa.
- Guardado y carga mediante Continue después de cerrar y abrir el juego.
- 30 FPS medidos en ventanas de 30 segundos: 29,7–30,0.
- GPU p50 de 24,7–25,1 ms en N. Sanity Beach.
- 2,15–2,19 GB PSS, de los cuales 0,81 GB eran gráficos.
- Audio sin underruns reportados.

**No está demostrado:** completar un nivel manualmente, jugar Crash 2 o Crash 3, ni ejecutar en Mali-G52 MP1 o en un dispositivo de 4 GB. El autor aclara que el nivel no fue completado y que Crash 2/3 no se probaron.

## Android: API y driver

El host Android de upstream:

- Se compila para `arm64-v8a`.
- Usa `ANDROID_PLATFORM=android-29` en su guía de compilación.
- Solicita Vulkan 1.1 al crear la instancia (`VK_API_VERSION_1_1`).
- Abre `libvulkan.so` del sistema por defecto.
- Tiene un mecanismo opcional `DM_VK_DRIVER` para drivers alternativos, pero en el commit fijado lo habilita solo para Adreno y Samsung Xclipse. En Mali ignora esa variable y usa el driver del sistema.

El código de upstream ya contiene rutas específicas para Mali, entre ellas:
- adaptación de shaders cuando falta `vertexPipelineStoresAndAtomics`;
- rutas alternativas para escrituras de memoria desde vertex;
- acceso a memoria global mediante buffers/Hardware Buffers sin depender de que el driver anuncie mapas colocados;
- selección de funciones Vulkan según las capacidades que informa el driver.

Esto hace que el **primer camino que se debe probar sea el driver Mali de fábrica**, no forzar PanVK por defecto.

## Perfil de memoria de Crash

El perfil publica:
- `mem_reserve=0x100000000`
- `mem_alias=0x10000000`
- `mem_stack=0x10000000`
- `app_pool=0xCD500000`
- `mem_used=0x5c00000`

El pool es un límite de espacio/heap del juego, no equivale a memoria residente. La medición de 2,15–2,19 GB PSS en el Fold sí es una señal real de presión para un teléfono que reporta unos 3,4 GB utilizables a Android. El consumo del G20 puede ser distinto; no debe extrapolarse como si fuera una medición.

## Driver stock del Moto G20: evidencia pública

FauxVkDB registra un Moto G20 con:
- Android 11, API 30.
- GPU Mali-G52.
- ABI `arm64-v8a`.
- Kernel 4.14.193.
- Vulkan stock 1.1.131.
- Memoria informada por Android: 3,4 GB.
- Driver de fábrica Mali r25p1.

El informe público del driver stock registra 45 de 47 comprobaciones aprobadas, una prueba de timeline semaphore que termina en crash y una prueba de estrés de memoria inconclusa. Las comprobaciones publicadas incluyen `geometryShader` y `tessellationShader` aprobadas.

No hay benchmark de juego en ese informe. Es una prueba de capacidades del driver, no una prueba de Crash NST.

## Por qué PanVK queda como alternativa y no como base

Hay builds PanVK recientes para Mali-G52, pero no son intercambiables sin comprobar sus características:

- La comparación pública de `panvk_faux123_v1.1.9` contra el G52 stock muestra que el driver personalizado gana Vulkan 1.3 y más extensiones, pero deja de anunciar `geometryShader` y `tessellationShader`, que sí aparecen aprobadas en el driver stock.
- La comparación pública de Mesa PanVK Android v26.3.1 para G52 también no valida un benchmark compartido y deja características sin probar; además el repositorio de construcción documenta un perfil G52 como pendiente/no validado en su matriz de perfiles.
- El build `JimVulkan/mali-panvk` compila para Android API 31; el Moto G20 está en API 30. Hace falta una auditoría de símbolos y una reconstrucción compatible antes de considerarlo.
- La ruta alternativa de DroidPlay exige modificar su filtro de GPU, que actualmente descarta `DM_VK_DRIVER` en Mali. No se hará esa modificación hasta elegir un driver que conserve las funciones que Crash necesita.

Por estas razones, el orden de evaluación es: **driver stock primero; PanVK solo si se demuestra que aporta una mejora necesaria y no elimina una función usada por Crash**.

## Requisito de shaders en tiempo de ejecución

El perfil documenta dos shaders GLSLC de las películas que el juego compila durante el arranque. La prueba publicada compara capturas Mac y Android byte por byte, y la guía de upstream indica que la preparación Android de este perfil usa capturas de una build Mac.

El README del perfil confirma que las dos capturas GLSLC obtenidas en Android son byte a byte idénticas a las capturas Mac. El plan es ejecutar el juego en Android, exportar esos dos archivos reales por SAF y colocarlos localmente en la carpeta glslc_capture de la extracción. El build oficial debe entonces reutilizarlos sin construir el host Mac; esto aún debe verificarse con una ejecución real. La ROM y sus claves permanecerán siempre en el equipo del usuario.

## Decisiones para nuestro port

1. Usar DroidPlay Core v0.8.14 fijado al SHA anterior.
2. Compilar primero el host Android ARM64 sin datos del juego en GitHub Actions.
3. No introducir PanVK en la build por defecto.
4. No cambiar el filtro Mali de `DM_VK_DRIVER` sin una prueba de driver y shaders.
5. No publicar el objetivo de 30 FPS como resultado hasta tener medición real.
6. No añadir controles de resolución/calidad que el perfil de Crash no soporte todavía.
7. Mantener ROM, claves, PAK, IGZ, shaders y capturas derivadas fuera del repositorio y de CI.
