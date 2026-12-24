# Crash 1 Android — reglas obligatorias de continuidad

Estas reglas se deben leer completas **al comienzo de cada sesión o continuación de trabajo**, antes de inspeccionar, editar, compilar o ejecutar pruebas. Son acumulativas con las instrucciones generales del repositorio y no las reemplazan.

## 1. Inicio obligatorio de cada continuación

1. Leer este archivo completo.
2. Leer `PORT_STATUS.md`, `CRASH1_ANDROID_RUNTIME_AUDIT.md`, `CRASH1_ON_DEVICE_RECOMPILATION.md` y `ANDROID_REFERENCE_INTEGRATION.md`. Leer además el documento específico del área que se vaya a tocar.
3. Consultar la rama real `port/crash-trilogy-android5-armv7`, HEAD, commits recientes y estado de workflows/artifacts antes de decidir qué hacer. No asumir que el estado descrito en una conversación anterior sigue vigente.
4. Revisar los cambios existentes antes de editar. Preservar trabajo del usuario y no sobrescribir ni revertir cambios ajenos.
5. Continuar desde el estado real del proyecto; no volver a empezar con planes genéricos ni pedir que el usuario repita información ya documentada.

## 2. Forma de trabajar

- Investigar primero código, logs, configuración, historial y referencias relevantes. Comparar cada solución de referencia con este port y sus restricciones antes de adaptarla.
- Usar continuamente PS1Recomp upstream como referencia principal y conservar el core PS1Recomp. Las referencias Android/Crash sirven para patrones concretos de integración, no para reemplazar la arquitectura central.
- Agrupar cambios relacionados. Hacer primero comprobaciones estáticas y pruebas unitarias cuando correspondan.
- **No compilar en cada iteración.** Compilar o ejecutar una prueba solo cuando sea necesaria para validar una hipótesis o un conjunto coherente de cambios. Reutilizar builds y artefactos que correspondan exactamente al mismo código/configuración. No disparar workflows redundantes.
- Antes de iniciar un workflow, identificar qué pregunta valida, qué commit valida y si ya existe una ejecución/artifact equivalente. No ejecutar varios workflows solapados.
- No hacer cambios especulativos para “probar suerte”. Si la evidencia no alcanza, agregar instrumentación de bajo costo, explicar qué variable discrimina las hipótesis y luego ejecutar una única prueba útil.
- Mantener los diagnósticos fuera del hot path cuando sea posible; en el objetivo Mali-450/1 GiB, no agregar escaneos o logs por frame sin justificación.
- Mantener intacto el backend WGPU de escritorio. Las adaptaciones GLES2/Android deben estar condicionadas a Android y no degradar el escritorio.
- No tocar HUD/hotbar ni sustituir controles existentes salvo solicitud expresa.

## 3. Restricciones del objetivo

- Android 5.1 / API 22, ARMv7 `armeabi-v7a`, GLES2 / GLSL ES 1.00, SDL2, dispositivo de baja memoria (referencia Mali-450 y 1 GiB).
- Conservar PS1Recomp upstream fijado en `49c4a5164149a0b0eeaf1299f7cffa56d5ee1df1`, salvo que el usuario autorice expresamente cambiar el pin.
- Mantener el flujo: instalar APK, importar BIN/CUE propio mediante SAF, validar/analizar el ejecutable, generar C++ con PS1Recomp, compilar en el dispositivo y cargar el módulo versionado.
- No subir ROM, BIOS, ejecutable del juego, código generado privado ni bibliotecas privadas del juego al repositorio público.
- Los controles táctiles deben llegar al mando PS1 a través de la ruta SDL ya integrada.
- Los errores deben producir un log copiable y guardado automáticamente en Descargas.
- No afirmar que el juego es jugable hasta demostrar arranque, entrada en N. Sanity Beach y control efectivo del personaje.

## 4. Evidencia y comunicación

- No afirmar que una compilación, test, workflow, instalación, carga de módulo o ejecución terminó correctamente sin consultar su resultado exacto.
- Distinguir claramente entre APK bootstrap/shell, smoke test del compilador, carga de un módulo de prueba y juego Crash 1 realmente jugable. No confundirlos.
- Registrar commit, workflow/run ID, resultado, artefacto y limitaciones en los documentos de estado/auditoría correspondientes.
- Dar actualizaciones breves en español, centradas en el siguiente paso concreto y los resultados verificables. Evitar narración repetitiva y no detenerse a pedir permiso para tareas ya autorizadas.
- Si falta un archivo BIN/CUE privado o acceso al dispositivo, decirlo claramente; no fingir acceso a archivos o hardware del usuario.

## 5. Limpieza y publicación

- Limpiar archivos temporales, APKs antiguos, builds y herramientas solo después de verificar que no contienen trabajo activo ni evidencia necesaria y que no son dependencias de otros proyectos.
- Mantener GitHub como fuente de continuidad cuando el usuario solicite trabajar allí. Subir los cambios útiles y coherentes; no subir secretos ni datos privados.
- No borrar ni reemplazar artefactos válidos antes de confirmar que existe una alternativa verificada.
- Al terminar una sesión, actualizar los documentos de estado con lo hecho, lo comprobado, lo pendiente y el siguiente paso reproducible.

## 6. Prioridad actual

Resolver el bloqueo de progresión desde la intro hacia el menú/carga del nivel, y demostrar entrada jugable a N. Sanity Beach. Priorizar evidencia del estado del guest, VBlank/contadores, callbacks/event queue, CD y render/presentación. No cambiar temporización ni callbacks sin evidencia que identifique la causa.
