# Compatibilidad pública — Motorola Moto G20

Esta matriz usa fichas técnicas, documentación de software y pruebas publicadas por terceros. **No requiere ADB ni comandos en el teléfono.** Las características del modelo son evidencia de referencia; no equivalen a una prueba de Crash NST.

## Hardware de referencia publicado

| Elemento | Dato |
|---|---|
| Modelo | Motorola Moto G20 / moto g(20), familia XT2128 |
| SoC | Unisoc T700 (Tangula T700) |
| CPU | 2 Cortex-A75 + 6 Cortex-A55, hasta 1,8 GHz |
| GPU | Arm Mali-G52 MP1, Bifrost v7 |
| RAM física | 4 GB |
| Memoria que Android informa en un registro de dispositivo | 3,4 GB |
| Pantalla | 1600 × 720, 90 Hz |
| Sistema publicado | Android 11, API 30 |
| ABI | arm64-v8a |
| Kernel | Linux 4.14.193 |
| Vulkan stock | 1.1.131 |
| Driver stock | Mali r25p1 |

Fuentes principales:
- Notebookcheck, ficha y análisis del Moto G20: https://www.notebookcheck.net/Motorola-Moto-G20-smartphone-review-A-fast-screen-in-the-affordable-smartphone.550093.0.html
- Device Info, propiedades reportadas para Moto G20: https://www.deviceinfo.app/devices/motorola/moto-g20/
- FauxVkDB, dispositivo y driver stock: https://fauxvkdb.canonspike.com/es/device/motorola-moto-g-20

## Prueba pública del driver stock

FauxVkDB contiene dos informes del driver Mali r25p1 en un Moto G20. La página del driver muestra:
- 45/47 comprobaciones aprobadas.
- Una comprobación de `VK_KHR_timeline_semaphore` terminó en crash.
- Una prueba `stress.submit_memory` quedó inconclusa.
- `geometryShader` y `tessellationShader` aparecen como aprobadas.
- No hay benchmark de rendimiento compartido en ese dispositivo.

Interpretación: el driver stock no es perfecto, pero sí tiene una base Vulkan 1.1 y conserva dos capacidades importantes que las builds PanVK consultadas no anuncian en G52 MC1. El informe no ejecuta Crash NST ni demuestra estabilidad prolongada.

## Compatibilidad con DroidPlay Core

El commit fijado de DroidPlay Core:
- crea una instancia Vulkan con API 1.1;
- usa el driver del sistema por defecto;
- incluye adaptaciones para Mali cuando faltan algunas funciones;
- no habilita el cargador de drivers alternativos `DM_VK_DRIVER` para Mali en su código actual.

Por versión de API y ABI, el Moto G20 cumple el mínimo de compilación Android ARM64 documentado por el proyecto (API 29). Esto no confirma que todos los límites, formatos, extensiones o shaders de Crash funcionen.

## Memoria: principal riesgo

La prueba de Crash NST en el Galaxy Z Fold 8 informa 2,15–2,19 GB PSS, incluidos unos 0,81 GB gráficos. El Moto G20 tiene 4 GB físicos y una fuente de dispositivo informa 3,4 GB como memoria que Android puede presentar al sistema.

No se puede asumir que el G20 tenga suficiente margen: Android, el launcher, el driver, el runtime, texturas, shaders y el juego comparten la RAM. Tampoco se debe confundir el `app_pool` virtual del perfil con memoria física residente.

**Gate obligatorio:** analizar los límites del perfil y los picos de memoria del runtime antes de intentar una sesión larga. Si aparece presión de memoria, reducir cachés y recursos duplicados primero; no recortar arbitrariamente el pool del juego sin localizar qué asignaciones lo necesitan.

## Gráficos y PanVK

El driver stock del G20 es el punto de partida recomendado.

Las pruebas comparativas públicas de PanVK en Mali-G52 muestran:
- PanVK puede elevar la versión Vulkan y añadir extensiones.
- En `panvk_faux123_v1.1.9`, el G52 MC1 deja de anunciar `geometryShader` y `tessellationShader`; el driver stock sí los anuncia y los pasa en las pruebas.
- Mesa PanVK Android v26.3.1 también tiene diferencias y limitaciones por perfil; no existe benchmark común que demuestre que sea más rápido en el G20.
- Una build PanVK de otra rama compila para API 31, mientras que el Moto G20 es API 30.

El perfil de Crash documenta un shader de geometría. Por tanto, no se debe elegir PanVK solo porque exponga Vulkan 1.3. Hay que comprobar primero qué características concretas necesita el juego y si el runtime puede emularlas.

## Rendimiento publicado del Moto G20

Notebookcheck registra para el Moto G20:
- Basemark GPU 1.2 Vulkan Medium Offscreen 1080p: **15,81 FPS**.
- Basemark GPU Vulkan Medium Native: **22,58 FPS**.
- Vulkan Simple Offscreen 1280×720: **104,6 FPS** (escena simple; no representa un juego completo).
- 3DMark Wild Life: **719 puntos**.

Son benchmarks sintéticos y no predicen directamente Crash NST, pero muestran que la GPU tiene poco margen. La referencia de 30 FPS en Adreno 840 no es transferible al G52 MP1.

## Objetivo de rendimiento

- Objetivo de diseño: 30 FPS.
- Presupuesto de 30 FPS: 33,33 ms por frame.
- Referencia de Crash en Adreno 840: GPU p50 24,7–25,1 ms en N. Sanity Beach, con CPU, presentación y demás trabajo todavía por sumar.
- El G20 tiene una GPU de entrada Mali-G52 MP1; no existe una medición pública de Crash NST en este teléfono.

Conclusión de rendimiento: 30 FPS es una meta muy exigente y no demostrada; con el modo por defecto puede ser poco probable. No se debe prometer ni descartar sin medir. El runtime permite presentar `op_mode=handheld` (720p) a juegos que consultan el modo de operación, pero el perfil Crash actual no lo fija ni tenemos evidencia de que Crash ajuste su resolución al consultarlo. Se estudiará como perfil experimental para el G20, no como ajuste confirmado. El perfil actual de Crash no documenta un control `render_base`/`RENDER_SCALE`; no se añadirá un selector de resolución fingido.

## Matriz de aceptación

| Área | Estado basado en fuentes |
|---|---|
| Android 11 / API 30 | <badge>Compatible por versión mínima</badge> |
| ARM64 | <badge>Compatible por ABI publicada</badge> |
| Vulkan 1.1 | <badge>Versión suficiente para la instancia del host</badge> |
| Driver stock G20 | <badge>Pruebas parciales: 45/47</badge> |
| Geometry shader stock | <badge>Prueba de función aprobada</badge> |
| PanVK G52 MC1 | <badge color="warning">No usar como predeterminado</badge> |
| Crash NST en G20 | <badge color="warning">Sin prueba pública encontrada</badge> |
| Memoria del juego | <badge color="warning">Riesgo alto por 4 GB</badge> |
| 30 FPS | <badge color="warning">Objetivo no verificado</badge> |

## Criterio de comunicación

No se pedirá ADB como requisito de investigación. Si en una etapa posterior hace falta validar un APK real, se podrá usar una prueba manual y logs exportados desde la propia aplicación, sin convertir ADB en condición para avanzar con el análisis y la compilación del código.
