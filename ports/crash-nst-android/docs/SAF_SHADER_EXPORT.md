# Captura GLSLC de Crash NST desde Android y reutilización local

## Hecho confirmado en upstream

El perfil oficial de Crash NST (0100D1B006744000, base 1.0.0) necesita dos shaders que subsdk0 compila al arrancar para la película Bink:

- 5bd75993ec1facc2.glslc — vertex, key 501595e5351f0131.
- 88e276f8d34c2fbc.glslc — pixel, key 68cecab93682bb22.

El README del perfil en DroidPlay Core, commit f9c4792d9a86ba67381562739c069f40d037943f, declara expresamente que la captura hecha en el teléfono Android y la captura Mac son byte a byte idénticas. La compilación upstream normal construye un host Mac para capturarlas cuando aún faltan. Por tanto, una exportación SAF real desde Android sí puede sustituir ese paso Mac, siempre que se hayan generado las dos capturas reales y se verifiquen íntegramente.

Esto no equivale a crear un perfil provisional ni a copiar datos del perfil. Las capturas se generan ejecutando el juego y su propio compilador GLSLC.

## Estado

- SHA upstream fijado: f9c4792d9a86ba67381562739c069f40d037943f.
- Los dos nombres, title ID y shader keys están verificados contra el README y game.tsv upstream.
- Validador ZIP PC: implementado.
- Comprobación de magic GLSLC 0x19866891 y longitud interna en offset 0x44: implementada.
- Pruebas sintéticas: implementadas.
- Exportación SAF dentro del launcher Android: pendiente.
- Captura real Android, exportación real y compilación final: pendientes.

## Flujo propuesto

1. La primera ejecución debe seguir el procedimiento provisional de `docs/SHADER_CAPTURE_WORKFLOW.md`: worktree temporal del SHA fijado sin la carpeta del perfil Crash, primera pasada con `--no-push` para generar el perfil por encuesta y segunda pasada sin esa opción para instalar el juego. No intentar una instalación inicial con el perfil oficial mientras falten sus capturas.
2. Ejecutar la build provisional en Android hasta que el compilador del juego genere los dos archivos en `Android/data/org.nxnative.android/files/games/0100D1B006744000/glslc_capture/`.
3. Añadir en el launcher una acción específica "Exportar shaders de Crash". El código debe leer solo los dos nombres exactos dentro del directorio del title ID esperado.
4. Generar ZIP en cache privado y entregar el destino al usuario mediante `ACTION_CREATE_DOCUMENT`. Sin permisos generales de almacenamiento ni necesidad de usar ADB para extraer las capturas.
5. En el PC, validar ZIP y cabeceras GLSLC; después instalar los archivos en la carpeta de extracción local de la versión que el script usa para `glslc_capture/`.
6. Volver al checkout oficial, con el perfil Crash registrado intacto, y reejecutar el build para que `capture_glslc` vea que el conjunto `glslc_wanted` ya está completo y reutilice los archivos. Confirmar en el log que aparece la reutilización, no "building the Mac host".
7. Continuar split, traducción Vulkan, host Android y empaquetado. Comparar hashes y claves del shader map.

## Contrato del ZIP

Entradas únicas en raíz:
- manifest.json
- 5bd75993ec1facc2.glslc
- 88e276f8d34c2fbc.glslc

Manifest: schema_version=1, title_id, files[] con name, size_bytes y sha256. El validador verifica title ID, lista exacta, rutas, duplicados, CRC, límites, magic GLSLC, longitud interna y SHA-256.

Validar:
    python ports/crash-nst-android/scripts/validate_glslc_export.py capture.zip

Instalar en el directorio de extracción local de la versión:
    python ports/crash-nst-android/scripts/validate_glslc_export.py capture.zip --install-into /ruta/local/version-dir

El script crea version-dir/glslc_capture/. Se niega a sobrescribir una captura existente distinta.

## Integración SAF Android

Crear LauncherShaderCaptures.java en org.nxnative.android:
1. Resolver games/TITLE_ID/glslc_capture desde el directorio privado de la app.
2. Validar los dos nombres exactos y cabeceras antes de exportar; no aceptar rutas de la UI.
3. Escribir ZIP temporal en cache privado, hashes SHA-256 y manifest.
4. Cerrar/sync y renombrar atómicamente.
5. Lanzar ACTION_CREATE_DOCUMENT, CATEGORY_OPENABLE, MIME application/zip.
6. Persistir estado antes del selector; manejar cancelación, recreación de Activity, proveedor SAF que falla y limpieza.
7. Copiar al URI mediante ContentResolver en worker thread. No borrar nunca los originales.
8. Integrar en una sección independiente del menú de Crash, no en Save rows.

Patch versionado sobre el SHA upstream. No modificar directamente upstream ni actualizar el SHA sin revisar el diff.

## Pruebas y límites

- Tests sintéticos ZIP válido, title ID incorrecto, hash incorrecto, captura faltante, cabecera incorrecta, CRC roto, duplicados, path traversal, tamaño excesivo.
- En Android: no hay capturas, una sola captura, cancelación, proveedor sin escritura, Activity recreada, poco espacio.
- Con dump local del usuario: exportar las capturas reales, validar, instalar y comprobar que el build reutiliza las capturas sin construir host Mac.
- Esta equivalencia de capturas no demuestra compatibilidad Mali ni rendimiento en Moto G20.
- No subir ZIP, capturas, ROM, claves ni archivos derivados a GitHub Actions. CI solo usa datos sintéticos.
