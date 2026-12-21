# PavoHorizon Android 5 — adaptación desde Horizon Android 0.7.8 ARMv7

Esta rama se dedica a adaptar Horizon Android 0.7.8 de 32 bits a dispositivos Android 5 de gama baja. No se toma Starling actual ni Horizon Nightly como base del cliente.

**Reglas obligatorias para cada continuación:** leer completo [`ANDROID5_CONTINUATION_RULES.md`](ANDROID5_CONTINUATION_RULES.md) antes de retomar trabajo o responder sobre esta rama. El verificador de cierre exige que el archivo exista.

## Base de código fijada
- Proyecto: Horizon Android, repositorio `starling-client/starling`.
- Versión: tag `v0.7.8`.
- Commit exacto: `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29`.
- Arquitectura: `armeabi-v7a` (Rust target `armv7-linux-androideabi`).
- Comando de compilación upstream: `python tools/android_build.py --abi armeabi-v7a --public`.
- Fuente: https://github.com/starling-client/starling/tree/68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29

La versión 0.7.8 incluye una compilación ARMv7 experimental. Su propio script asigna API 27 a las ABI antiguas (ARMv7 y x86), y el manifiesto requiere OpenGL ES 3.0. La compilación ARM32, por tanto, no significa compatibilidad con Android 5.

## Dispositivo objetivo
- Android 5.1 / API 22.
- ARMv7 de 32 bits (armeabi-v7a).
- 1 GB de RAM.
- GPU Mali-450 MP.
- OpenGL ES 2.0.
- Resolución de referencia: 1280×720.

## Bloqueos verificados
1. **Android API:** Horizon 0.7.8 establece `minSdk=27` para ARMv7. Android 5.1 es API 22. Hay que auditar y reemplazar APIs Java/Android, permisos, servicios y bibliotecas nativas que no existían en API 22. En el adaptador SAF ya se identificó un caso concreto: `DocumentsProvider.findDocumentPath` y `DocumentsContract.Path` son API 26; esa implementación opcional debe retirarse o aislarse antes de cargar el provider en API 22.
2. **Gráficos:** el manifiesto de 0.7.8 declara OpenGL ES 3.0 obligatorio. La Mali-450 de referencia solo informa GLES 2.0. El renderer, shaders, formatos, extensiones y límites de textura deben adaptarse; cambiar el manifiesto no crea soporte GLES2.
3. **Audio:** el cliente Android usa AAudio. Debe evaluarse un backend disponible en API 22, como OpenSL ES, o una compilación de diagnóstico sin audio mientras se implementa el backend.
4. **Memoria:** la compilación ARMv7 de 0.7.8 no garantiza que el juego quepa en 1 GB. Hay que presupuestar atlas, workers, cachés y buffers de audio/GPU y medir el pico real. La resolución de salida 1280×720 y la distancia de chunks solicitada se conservan: no se permite reducirlas para alcanzar FPS. Se admite un modo opcional de efectos reducidos.
5. **Dependencias:** Rust, NDK, wgpu/winit y crates nativos deben compilar y enlazar para ARMv7 con un nivel mínimo API 22. Se comprobarán símbolos ELF y llamadas a APIs nuevas.

## Compilación de referencia
El workflow `.github/workflows/pavohorizon-078-armv7-baseline.yml` reproduce el APK ARMv7 original con mínimo API 27. La ejecución CI #45109695067 terminó correctamente: APK firmado, arquitectura `armeabi-v7a`, `minSdk=27`, auditoría aprobada. El artefacto `pavohorizon-078-armv7-api27-baseline` se conserva en GitHub Actions hasta el 23-12-2026. Este APK no instala en Android 5.1 y solo sirve como referencia reproducible.

## Etapas de trabajo
### 1. Reproducir la base original
- Compilar el tag exacto `v0.7.8` para `armeabi-v7a` sin cambiar su mínimo API 27.
- Guardar APK, metadatos, dependencias y logs como baseline.
- No mezclar cambios de Starling posterior ni del port Nightly.

### 2. Compatibilidad Android 5
- Bajar el mínimo de API de forma controlada a 22.
- Reemplazar las llamadas Android incompatibles y probar ciclo de vida, almacenamiento, red, teclado y controles.
- Sustituir AAudio por un backend compatible con API 22.
- Crear una APK de diagnóstico para comprobar instalación y arranque en API 22 antes de integrar el juego completo.

### 3. GLES 2.0
- Auditar el uso de wgpu y el backend GLES de la revisión fijada.
- Determinar si el renderer puede adaptarse a GLES2 o si requiere un backend específico.
- Reducir o reescribir shaders y rutas gráficas que dependan de GLES3.
- Probar en Mali-450 real; no aceptar una compilación exitosa como prueba de renderizado.

### 4. Gama baja
- Aplicar presupuestos de memoria y un modo opcional de efectos reducidos, sin cambiar la resolución de salida ni la distancia de renderizado.
- Optimizar scheduling, workers, culling, batching, uploads y reutilización de buffers; no ocultar trabajo reduciendo la distancia de chunks.
- Reducir memoria temporal de atlas, chunks, texturas y audio sin perder recursos activos ni provocar recargas incompletas.
- Medir RAM, FPS, percentiles de tiempo de frame, cierres y temperatura.

### 5. Entrega
- Generar APK `armeabi-v7a` con `minSdkVersion 22`.
- Verificar que no contiene bibliotecas ARM64 ni símbolos Android posteriores a API 22.
- Instalar y probar en Android 5.1: launcher, descarga/preparación, menú, mundo local, controles, guardado, red y audio.
- Publicar logs y limitaciones reales.

## Criterios de aceptación
- Instala y arranca en Android 5.1/API 22.
- Ejecuta en ARMv7 sin bibliotecas ARM64.
- Renderiza en GLES 2.0 real, sin exigir Vulkan ni GLES3.
- No agota la memoria del dispositivo objetivo al abrir un mundo de prueba.
- Se documentan las pruebas físicas; una compilación CI no equivale a validación en teléfono.

## Aislamiento
Todos los cambios específicos de Android 5 permanecen en `port/android-5-low-end`. No modificar ni fusionar automáticamente la rama principal, la rama PC ni la Android moderna.

## Auditoría detallada del backend gráfico (23-11-2026)

Se revisó el código de Horizon 0.7.8 fijado arriba y el código fuente de la dependencia exacta wgpu 30.0.1.

### Resultado: wgpu 30.0.1 no ofrece GLES 2.0

- horizon-client-render/Cargo.toml fija wgpu = 30.0.1 y activa el backend gles en plataformas que no son macOS.
- wgpu-hal/src/gles/mod.rs de wgpu 30.0.1 se identifica explícitamente como backend OpenGL ES 3; sus rutas de buffers, vertex layouts y bindings se diseñaron para GLES3.
- Más concluyente aún: wgpu-hal/src/gles/egl.rs crea el contexto EGL solicitando EGL_CONTEXT_MAJOR_VERSION = 3 (GLES 3.0 o superior). Gles3MinorVersion solo selecciona versiones menores de GLES3; no permite solicitar GLES2.
- El renderer de Horizon usa texture_2d_array, múltiples capas de atlas, tipos enteros, interpolación flat, muestreo con gradientes/nivel y shaders WGSL traducidos por Naga. No basta con sustituir la petición EGL: GLES2 carece de varias de esas capacidades en su núcleo.
- El adaptador actual de Horizon ya transforma parte de WGSL para las peculiaridades de GLES3 (terrain_source.rs); no existe una ruta GLES2 paralela en esta revisión.

Fuentes de código fijadas:
- wgpu 30.0.1 — GLES backend: https://github.com/gfx-rs/wgpu/blob/v30.0.1/wgpu-hal/src/gles/mod.rs
- wgpu 30.0.1 — creación EGL del contexto GLES: https://github.com/gfx-rs/wgpu/blob/v30.0.1/wgpu-hal/src/gles/egl.rs
- Horizon 0.7.8 — dependencias del renderer: https://github.com/starling-client/starling/blob/68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29/crates/horizon-client-render/Cargo.toml
- Horizon 0.7.8 — renderer y shaders: https://github.com/starling-client/starling/blob/68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29/crates/horizon-client-render/src/gfx.rs

### Decisión técnica

No se debe intentar hacer pasar Mali-450 GLES2 por GLES3 cambiando solo el manifiesto, el número de versión EGL o los límites reportados. Eso sería inseguro y acabaría en fallo de creación del contexto, compilación de shaders o recursos incompatibles.

Hay dos rutas técnicamente honestas:

1. Ruta preferida si el dispositivo realmente expone GLES3: conservar wgpu y Horizon 0.7.8, detectar capacidades reales en el televisor y desactivar individualmente las funciones opcionales no soportadas. Esta ruta no se puede asumir para la Mali-450 indicada.
2. Ruta necesaria para GLES2 real: crear un backend de renderizado GLES2 independiente y migrar las operaciones gráficas de Horizon fuera de wgpu. Implica reescribir shaders a GLSL ES 1.00, sustituir texture arrays por atlas 2D/selección de regiones, rediseñar atributos e interpoladores, y revisar render targets, blending, profundidad, texturas y buffers. Es un port de renderer, no un ajuste pequeño de compatibilidad.

### Próximo paso seguro

Antes de reescribir el renderer, preparar una prueba de capacidades que registre en el dispositivo real GL_VERSION, GL_RENDERER, GL_EXTENSIONS, límites de textura/unidades, formatos de framebuffer y EGL. Si confirma solo GLES2, se mantiene wgpu fuera de la ruta gráfica del dispositivo y se estima el port GLES2 como subsistema separado. No se activará un fallback silencioso que prometa compatibilidad inexistente.
