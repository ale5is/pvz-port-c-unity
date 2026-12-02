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
- Clase de exportación SAF: implementada en `patches/droidplay-f9c4792/crash/LauncherShaderCaptures.java`.
- Patcher de integración con SHA/blob precondicionados: implementado en `patches/droidplay-f9c4792/apply_patch.py`.
- Aplicación del patch sobre checkout temporal, compilación Java y prueba SAF en dispositivo: pendientes.
- Captura real Android, exportación real y compilación final: pendientes.

## Flujo propuesto

1. La primera ejecución debe seguir el procedimiento provisional de `docs/SHADER_CAPTURE_WORKFLOW.md`: worktree temporal del SHA fijado sin la carpeta del perfil Crash, primera pasada con `--no-push` para generar el perfil por encuesta y segunda pasada sin esa opción para instalar el juego. No intentar una instalación inicial con el perfil oficial mientras falten sus capturas.
2. Ejecutar la build provisional en Android hasta que el compilador del juego genere los dos archivos en `Android/data/org.nxnative.android/files/games/0100D1B006744000/glslc_capture/`.
3. Aplicar el patcher versionado al checkout temporal exacto del SHA upstream: `python3 ports/crash-nst-android/patches/droidplay-f9c4792/apply_patch.py /ruta/droidplay-core`. El script comprueba el commit y el blob SHA de `Launcher.java`, y rechaza anclas ambiguas o archivos ya existentes.
4. La nueva sección aparece solo en los ajustes del title ID Crash. Usa `ACTION_CREATE_DOCUMENT`, `CATEGORY_OPENABLE` y MIME `application/zip`; no pide permisos generales ni recorre otras carpetas. Guarda el title ID seleccionado en preferencias para sobrevivir a la recreación de Activity.
5. La exportación corre en un worker, acepta solo los dos nombres fijos, comprueba el magic/longitud GLSLC y límite de tamaño, calcula SHA-256, crea el manifest y transmite ZIP al URI SAF. Comprueba que los archivos no cambiaron durante la escritura, limita cada bloque copiado al tamaño inspeccionado (si un archivo crece, aborta antes de escribir el bloque excedente) y no borra automáticamente el documento elegido si ocurre un error (para no eliminar un archivo previo que el usuario haya seleccionado para sobrescribir); si queda un ZIP incompleto, el usuario puede descartarlo desde el proveedor. Los originales nunca se modifican.
6. En el PC, validar ZIP y cabeceras GLSLC; después instalar los archivos en la carpeta de extracción local de la versión que el script usa para `glslc_capture/`.
7. Volver al checkout oficial, con el perfil Crash registrado intacto, y reejecutar el build para que `capture_glslc` vea que el conjunto `glslc_wanted` ya está completo y reutilice los archivos. Confirmar en el log que aparece la reutilización, no "building the Mac host".
8. Continuar split, traducción Vulkan, host Android y empaquetado. Comparar hashes y claves del shader map.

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

La implementación fuente está en `patches/droidplay-f9c4792/crash/LauncherShaderCaptures.java`. Se integra mediante `patches/droidplay-f9c4792/apply_patch.py`, que exige el commit upstream exacto y verifica el blob SHA de `Launcher.java` antes de modificarlo. El patch:
- añade el helper al launcher y conecta el resultado del selector SAF;
- añade la sección solo a los ajustes de Crash, separada de las filas de partidas guardadas;
- persiste el title ID durante el selector para soportar recreación de Activity;
- cierra Crash antes de abrir el selector si el juego sigue ejecutándose;
- valida nombres, tamaño, magic y longitud interna; calcula SHA-256 y genera el manifest;
- escribe el ZIP en worker thread mediante `ContentResolver`, verifica que los archivos no cambiaron y no altera los originales. Si la escritura falla, informa el error y deja el documento incompleto para que el usuario decida si lo descarta; nunca elimina automáticamente el URI elegido.

La carpeta `Launcher.Game.dir` corresponde a `games/<title ID>` en el launcher upstream fijado; coincide con `DM_GLSLC_CAPTURE` de `front_android.c`, por lo que el helper busca `games/<title ID>/glslc_capture/` y no una carpeta de versión inventada.

Aplicación en un checkout desechable del SHA fijado:
```sh
python3 ports/crash-nst-android/patches/droidplay-f9c4792/apply_patch.py /ruta/droidplay-core
```
No aplicar sobre el checkout principal de upstream ni actualizar el SHA sin revisar el diff.

Compilar todos los fuentes Java de DroidPlay más el nuevo helper con el mismo nivel de lenguaje y API usados por el empaquetador:

Linux:
```sh
bash ports/crash-nst-android/scripts/verify_crash_java_patch_linux.sh /ruta/droidplay-core "$ANDROID_HOME"
```

Windows PowerShell:
```powershell
.\\ports\\crash-nst-android\\scripts\\verify_crash_java_patch_windows.ps1 -UpstreamRoot C:\\ruta\\droidplay-core -AndroidSdkRoot $env:ANDROID_HOME
```

Ambos verificadores aplican el patch al checkout indicado y compilan contra `platforms/android-35/android.jar`. Conviene usar una copia descartable del checkout upstream porque el patcher modifica `Launcher.java` y agrega el helper. La compilación Java de esta integración y la prueba SAF real en Android todavía están pendientes. Las pruebas Python cubren también la prevalidación de conflictos de extracción y el rechazo de destinos/enlaces simbólicos.

## Pruebas y límites

- Tests sintéticos ZIP válido, title ID incorrecto, hash incorrecto, captura faltante, cabecera incorrecta, CRC roto, duplicados, path traversal, tamaño excesivo.
- En Android: no hay capturas, una sola captura, cancelación, proveedor sin escritura, Activity recreada, poco espacio.
- Con dump local del usuario: exportar las capturas reales, validar, instalar y comprobar que el build reutiliza las capturas sin construir host Mac.
- Esta equivalencia de capturas no demuestra compatibilidad Mali ni rendimiento en Moto G20.
- No subir ZIP, capturas, ROM, claves ni archivos derivados a GitHub Actions. CI solo usa datos sintéticos.
