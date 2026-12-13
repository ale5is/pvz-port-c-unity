# Reglas obligatorias de trabajo — Android 5 GLES2

Leer este archivo antes de cada continuación de la migración.

## Alcance fijo
- Trabajar únicamente en este repositorio y en la rama `port/android-5-low-end`.
- Objetivo: Horizon 0.7.8 de 32 bits, Android 5.1/API 22, ARMv7 (`armeabi-v7a`) y GLES2 compatible con Mali-450.
- Mantener WGPU de escritorio intacto. EGL/GLES2 solo en el hilo Android que posee el contexto; un único propietario EGL.
- No cambiar hotbar, otros proyectos, ni componentes ajenos a la migración.
- No compilar APK ni ejecutar pruebas en dispositivo sin autorización expresa.

## Continuidad y honestidad
- Al terminar una tarea técnica, continuar con la siguiente tarea pendiente; no detenerse en avances pequeños ni repetir planes.
- Si una comprobación falla, investigar la causa, corregirla y repetir las comprobaciones afectadas antes de avanzar.
- No afirmar que se trabajó durante un tiempo determinado, que una prueba pasó o que una compilación terminó sin evidencia verificable.
- No inventar commits, resultados, archivos, compatibilidad ni código de Horizon upstream.
- No reemplazar implementaciones faltantes con pseudocódigo, stubs, listas de TODO o validaciones que solo aparenten completar la migración.
- Si una limitación externa impide continuar (permisos, runner, falta de fuente upstream o herramienta), identificar exactamente el bloqueo y continuar con trabajo independiente que sí pueda verificarse.

## Requisitos de implementación
- Mantener Loading → Game bloqueado hasta que el backend consuma el Frame completo y el grafo de pases requerido esté implementado y validado.
- Consumir datos del Frame v1 validado; no volver a leer directamente campos de Frame después del bind salvo preflight/serialización explícitamente justificados.
- Cada campo compuesto debe validar offsets, alineación, stride, conteos, overflow y límites antes de leer memoria.
- Los punteros prestados deben quedar ligados a la vida del FrameArena; no conservarlos después de la transacción.
- Preservar orden, blending, depth, scissor, texturas, animaciones, recuperación ante pérdida de contexto y límites de memoria de dispositivos de 1 GiB.
- Implementar y probar cada pase real de Horizon; no declarar paridad por tener solo primitivas GLES2.
- Mantener los fallbacks fail-closed: cualquier entrada o pase no soportado debe abortar antes de limpiar/presentar un frame parcial.

## Verificación y entrega
- Revisar el HEAD real de la rama antes de editar; usar actualizaciones con expected SHA para no pisar cambios concurrentes.
- Ejecutar verificaciones estáticas, pruebas unitarias y compilación nativa aplicables después de cada cambio.
- Distinguir siempre entre pruebas nativas, auditoría estática, compilación ARMv7/API 22 y prueba física en dispositivo.
- Verificar los resultados finales de GitHub Actions y sus jobs; un job omitido no cuenta como aprobado.
- Registrar rutas, código completo, dependencias, orden de aplicación, limitaciones y resultados reproducibles.
- No publicar ni afirmar que la migración está terminada mientras existan pases, adaptadores o handoffs pendientes.
