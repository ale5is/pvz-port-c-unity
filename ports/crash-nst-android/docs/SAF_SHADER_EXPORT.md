# Exportación SAF de capturas GLSLC — diseño

## Estado
- Auditoría del flujo upstream DroidPlay Core f9c4792: completada.
- Validador PC del ZIP: implementado en scripts/validate_glslc_export.py.
- Pruebas sintéticas del validador: implementadas.
- Clase Android que crea y exporta el ZIP por SAF: pendiente.
- Conexión al menú Android y prueba en Android 11: pendiente.
- No declarar completado hasta exportar un ZIP real desde una ejecución real del juego.

## Motivo
El perfil registrado de Crash (0100D1B006744000) necesita dos shaders GLSLC compilados durante el arranque:
- 5bd75993ec1facc2.glslc
- 88e276f8d34c2fbc.glslc

En Android, el runtime los guarda dentro del almacenamiento privado de la app. La ruta de escritorio upstream los recupera mediante ADB. El commit fijado no ofrece exportación SAF para estas capturas. LauncherSaves.java es un patrón de referencia para SAF, no una función de exportación de shaders ya existente.

## Integración Android propuesta
Crear LauncherShaderCaptures.java en org.nxnative.android:
1. Resolver el directorio de capturas del title ID desde el almacenamiento privado de la app; no aceptar rutas desde la UI.
2. Enumerar solo archivos regulares .glslc del title ID 0100D1B006744000. No recorrer games/ ni incluir saves, ROMFS, claves, logs o datos del juego.
3. Exigir los dos nombres exactos anteriores, ambos no vacíos. Si falta alguno, explicar que el juego debe iniciarse hasta que compile esos shaders.
4. Crear un ZIP temporal en cacheDir/shader-export. Escribir manifest.json y los dos shaders, calculando SHA-256 mientras se copian.
5. Manifest schema_version=1, title_id, generated_utc y files[] con name, size_bytes y sha256.
6. Cerrar y sincronizar el ZIP antes de renombrarlo atómicamente. Limpiar temporales en éxito y error.
7. Lanzar ACTION_CREATE_DOCUMENT + CATEGORY_OPENABLE, MIME application/zip y EXTRA_TITLE. No solicitar permisos generales de almacenamiento.
8. Guardar el title ID en SharedPreferences antes del selector: Android puede recrear Launcher mientras el picker está abierto.
9. En onActivityResult, distinguir un request code propio. URI nula/cancelación debe limpiar y volver sin error. Copiar usando ContentResolver.openOutputStream(uri, "w") en worker thread.
10. Si la escritura falla, intentar borrar el documento parcial con DocumentsContract.deleteDocument; nunca borrar las capturas originales.
11. Mostrar progreso y resultado en UI thread. Limpiar temporales al terminar y en el siguiente arranque si quedaron huérfanos.

## Puntos de integración auditados
- Launcher.java crea LauncherSaves en onCreate.
- Launcher.java delega onActivityResult a saves.result(req, res, data).
- Launcher.java añade saves.rows(game) al final de fill(); la exportación de shaders debe ser un bloque separado de los guardados.
- LauncherSaves.java demuestra ACTION_CREATE_DOCUMENT, CATEGORY_OPENABLE y ContentResolver.openOutputStream.

La modificación se aplicará como patch versionado sobre el SHA upstream fijado. El patch debe fallar si el contexto esperado cambió; no editar upstream ni mover silenciosamente el commit.

## Contrato del ZIP
El ZIP contiene exactamente tres entradas en raíz:
- manifest.json
- 5bd75993ec1facc2.glslc
- 88e276f8d34c2fbc.glslc

El validador PC comprueba title ID, nombres exactos, rutas seguras, duplicados, CRC, tamaño máximo, archivos no vacíos y SHA-256 antes de extraer. Ejecutar:
python ports/crash-nst-android/scripts/validate_glslc_export.py capture.zip --extract-to /ruta/local/glslc_capture

## Pruebas antes de declarar listo
- ZIP válido acepta y extrae.
- Captura ausente, SHA incorrecto o title ID incorrecto: rechaza.
- ZIP truncado/CRC incorrecto, ruta insegura, duplicados o tamaño excesivo: rechaza.
- URI cancelada: sin error ni temporales.
- Proveedor SAF sin escritura: informa fallo y conserva originales.
- Activity recreada durante el selector: recupera title ID correcto.
- Poco espacio o error durante ZIP/copia: limpia temporales parciales.
- Android 11: exportar a Downloads y a otro proveedor SAF.
- PC: validar ZIP real y comprobar que la build final consume ambas capturas.

## Seguridad
No subir ZIP, capturas, ROM, claves ni archivos extraídos a GitHub Actions. CI usa únicamente datos sintéticos.
