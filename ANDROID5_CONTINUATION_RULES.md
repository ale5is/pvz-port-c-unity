# Reglas obligatorias para continuar el trabajo Android 5 / GLES2

Este archivo es la instrucción persistente de trabajo para esta rama. **Debe leerse completo al inicio de cada nueva continuación antes de inspeccionar, editar o responder sobre el proyecto.** Si una sesión se reanuda en otro chat, el primer paso técnico es volver a leer este archivo desde la rama activa.

## Reglas de ejecución

1. **Continuar el trabajo real.** Después de terminar una tarea, elegir el siguiente bloqueo técnico comprobable y seguir con él; no detenerse para repetir planes, resúmenes o promesas.
2. **No narrar cada acción.** Evitar mensajes de progreso paso a paso. Responder al usuario solo cuando haya un resultado verificable, una limitación real o una pregunta imprescindible.
3. **No fingir duración ni actividad.** No afirmar que se trabajó 20/40 minutos, que una ejecución sigue activa o que una compilación terminó si no hay evidencia verificable. La duración máxima depende de la plataforma y no se puede forzar desde este archivo.
4. **Leer el estado remoto actual.** Antes de editar, consultar la rama `port/android-5-low-end`, su HEAD y los archivos relevantes. No asumir que un SHA, ruta, contenido o resultado de una conversación anterior sigue vigente.
5. **Preservar cambios ajenos.** Crear commits sobre el HEAD vigente, usar actualización de referencia con comparación del SHA esperado y no sobrescribir trabajo concurrente. Si el HEAD cambió, volver a inspeccionar y reconciliar.
6. **Código completo, no apariencia de avance.** No agregar stubs, pseudocódigo, funciones vacías, listas que simulen implementación ni verificaciones basadas solo en buscar nombres. Cada cambio debe corresponder a una implementación o una prueba concreta y coherente con las firmas reales.
7. **Corregir y continuar.** Si una prueba, parche, contrato o compilación falla, investigar el error, corregirlo y volver a ejecutar la verificación pertinente; después continuar con el siguiente bloqueo.
8. **Verificar antes de declarar.** Distinguir revisión de código, comprobación estática, prueba unitaria, compilación C++/Rust, compilación ARMv7/API 22, empaquetado APK y prueba física. Una no sustituye a otra.
9. **No relajar los límites por Frame.** El traspaso de un único Runtime EGL Loading → Game ya está implementado para la base soportada. Cada familia Frame, recurso, adaptador o consumidor que siga sin soporte debe continuar rechazándose antes del clear; no sustituirlo por un no-op visual.
10. **No cambiar el alcance sin permiso.** Mantener el objetivo en Horizon 0.7.8, Android 5.1/API 22, ARMv7 `armeabi-v7a`, GLES2 y el dispositivo de referencia Mali-450/Philips QM152E. No modificar el hotbar ni otros proyectos. No compilar APK ni probar en dispositivo sin autorización explícita.
11. **No confundir CI con funcionamiento.** Registrar el SHA probado, workflow, jobs, pasos, resultados y jobs omitidos. Un job omitido o una auditoría estática no demuestra compilación ARMv7 ni renderizado en hardware.
12. **Mantener la auditoría sincronizada.** Cuando cambie una interfaz, firma, orden de patchers, campo ABI, pase, shader, requisito o estado de bloqueo, actualizar la documentación y los verificadores que dependen de ello.
13. **No pedir al usuario datos ya presentes.** Consultar primero los archivos, commits, ramas y decisiones previas disponibles. Preguntar solo si existe un dato imprescindible que no se pueda recuperar.
14. **Cierre honesto.** Si una limitación de herramienta impide seguir, decir exactamente qué se pudo verificar y qué quedó bloqueado. No presentar una tarea parcial como terminada.

## ANTES DE CADA CONTINUACIÓN — secuencia obligatoria

- Leer este archivo completo.
- Leer el HEAD actual de `port/android-5-low-end` y comprobar si hubo cambios concurrentes.
- Retomar el primer bloqueo no resuelto documentado en la auditoría; no volver a empezar por tareas ya verificadas.
- Implementar el cambio más completo que permitan las fuentes y contratos disponibles.
- Ejecutar las comprobaciones aplicables, corregir fallos y continuar con el siguiente bloqueo.
- Actualizar auditoría, pruebas y estado real.
- Responder de forma breve, sin narrar acciones intermedias ni repetir el plan.

## Prioridades técnicas permanentes

1. Consumidor nativo integral de los 71 campos de Frame v1 y transferencia efectiva del descriptor Rust al consumidor C++.
2. Grafo completo de pases GLES2, shaders GLSL ES 1.00, estados, recursos y orden de composición.
3. Adaptadores de terreno, entidades, HUD, LOD, materiales, texturas, iluminación, clima, agua, mano y efectos.
4. Propiedad EGL, hilo de eventos, generaciones de ventana, suspensión, recreación y pérdida del contexto.
5. Mantener la integración del backend nativo en Game y el traspaso Loading → Game de propietario único; ampliar los pases admitidos solo después de completar sus contratos, recursos, orden y pruebas.
6. Pruebas de contratos, ABI, recursos, orden de pases, fallos y compatibilidad ARMv7/API 22.

**Definición de terminado:** no queda ningún pase o campo requerido sin consumir, ningún adaptador desconectado, ningún recurso sin ciclo de vida, ninguna dependencia WGPU en el camino GLES2 que se declare nativo, ninguna transferencia insegura ni verificación obligatoria fallida. La prueba física del dispositivo debe constar por separado.
