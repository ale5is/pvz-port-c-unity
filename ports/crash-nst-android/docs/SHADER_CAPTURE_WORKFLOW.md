# Auditoría del flujo GLSLC de Crash NST (DroidPlay Core f9c4792)

## Hallazgo confirmado en el código upstream

Crash NST compila dos shaders Bink durante el arranque mediante su propio GLSLC (subsdk0, llamado desde main). El perfil registrado dm/games/0100D1B006744000/game.tsv declara /glslc_capture/=runtime y exige esas capturas para que las tablas de shaders coincidan.

En dm/host/hle_glslc.c, la función capture() escribe cada salida GLSLC válida como <FNV-1a>.glslc en DM_GLSLC_CAPTURE. En Android, dm/android/front_android.c establece por defecto esa ruta en:

Android/data/org.nxnative.android/files/games/0100D1B006744000/glslc_capture

El código cambia permisos de los archivos a lectura para otros usuarios, pero eso no equivale a una exportación SAF ni garantiza que un gestor MTP pueda entrar a Android/data.

## Dos rutas distintas que no deben confundirse

### A. Perfil Crash registrado

El script upstream comprueba que estén todas las capturas enumeradas por shader_map.tsv. Si faltan, su flujo normal construye un host Mac y captura los dos shaders. Sin embargo, el README oficial de Crash en el commit fijado confirma que los archivos capturados en Android y Mac son byte a byte idénticos. Esto permite una ruta alternativa sin Mac: una primera ejecución real en Android genera los dos GLSLC, se exportan y se colocan en la carpeta glslc_capture de la extracción local de la versión. Al repetir el build, capture_glslc debe reconocer que el conjunto requerido está completo y reutilizarlo. Hay que comprobarlo en el log de la build, no asumirlo.

### B. Crear un perfil provisional genuino para la primera ejecución Android

El script upstream solo crea un perfil provisional mediante su encuesta cuando no encuentra un perfil registrado para ese title ID. No se debe copiar el perfil oficial ni renombrarlo.

**Corrección importante de búsqueda de perfiles:** `DM_GAMES_DIR` agrega directorios a la búsqueda; no reemplaza `dm/games`. `DM_GAMES_FIRST=1` solo cambia el orden y tampoco oculta los perfiles incluidos en el checkout. Por tanto, apuntar `DM_GAMES_DIR` a una carpeta vacía NO fuerza la encuesta. El flujo siguiente usa un worktree desechable del commit fijado y elimina allí la carpeta del perfil Crash, sin tocar el checkout original ni crear un commit.

Preparación conceptual en una terminal Git (usar una ruta temporal nueva y sustituir las rutas locales; no incluir dump ni keys en Git):

```sh
git worktree add --detach /ruta/temporal/droidplay-crash-survey f9c4792d9a86ba67381562739c069f40d037943f
rm -rf /ruta/temporal/droidplay-crash-survey/dm/games/0100D1B006744000
```

En Windows, hacer la misma operación desde PowerShell: `git worktree add --detach <ruta-temporal> f9c4792d9a86ba67381562739c069f40d037943f` y eliminar únicamente `<ruta-temporal>\dm\games\0100D1B006744000` dentro de ese worktree. No borrar ni renombrar esa carpeta en el checkout normal.

Primera pasada: desde el worktree temporal, ejecutar el script oficial contra la carpeta local que contiene la copia legal y sus claves, con `--no-push`. Como el perfil Crash no existe en ese worktree, el script debe decir que no encuentra perfil, ejecutar `bi.survey()`, escribir `<NSP folder>/<title ID>_build/profile/<title ID>/game.tsv` y generar el APK experimental. Verificar esos mensajes y la existencia del archivo; si no aparecen, detenerse. Esta primera pasada NO instala el APK ni copia archivos al teléfono.

Segunda pasada: repetir el mismo comando desde el mismo worktree temporal, esta vez SIN `--no-push`, para que el script encuentre el perfil provisional que creó en la carpeta local del juego, lo trate como provisional e instale el APK y los archivos. Esto requiere el mecanismo de instalación/distribución admitido por la build local. Después iniciar Crash y llegar al bumper de Activision para que el compilador del juego genere las capturas GLSLC.

Tras obtener ambas capturas, exportarlas por SAF, validarlas localmente y colocarlas en `<versión extraída>/glslc_capture/`. Solo entonces volver al checkout upstream normal, que conserva el perfil oficial, y ejecutar el build final. El log debe demostrar que reutiliza las capturas y no intenta construir el host Mac. No usar el perfil provisional para la entrega final.

Este flujo aún necesita build, instalación y arranque reales. Si la encuesta no conserva los requisitos especiales de Crash, la build provisional no arranca o no genera ambos archivos, detenerse y auditar la causa; no declarar funcional la APK.

### C. Perfil provisional/derivado

El código upstream también contempla perfiles provisionales: la app Android captura GLSLC al ejecutarlos y el empaquetador puede recuperar las capturas del teléfono mediante pull_captures(). El comando --update-shaders hace esa recuperación, traduce los shaders nuevos y actualiza los archivos del juego. Esa ruta oficial usa ADB; nuestra exportación SAF será una alternativa explícita, no un cambio en el formato de captura.

## Corrección aplicada al workstream

Se retiraron prepare_provisional_profile.py y los dos wrappers build_provisional_* porque solo copiaban el perfil registrado a otra carpeta. Esa operación no ejecuta la encuesta/creación de perfil provisional de DroidPlay y no demuestra que el empaquetador lo trate como provisional. La prueba sintética anterior solo probaba la copia, no una build ni la captura.

- No usar la copia del perfil oficial como método para evitar el requisito Mac.
- No publicar una APK provisional construida con ese método como funcional.
- No declarar resuelto el flujo sin verificar host_profile, run_time_missing, run_time_note, pull_captures y el modo de perfil que realmente selecciona la app de escritorio.
- Mantener el dump y las claves fuera de CI y GitHub.

## Implementación SAF añadida

La acción de exportación de capturas ya está implementada en `patches/droidplay-f9c4792/crash/LauncherShaderCaptures.java` y se integra mediante el patcher fijado. Reutiliza el patrón SAF de `LauncherSaves.java`:

1. Añadir una acción 'Exportar shaders de ejecución' en los ajustes del juego.
2. Crear un ZIP temporal dentro del almacenamiento privado de la app con los archivos .glslc de ese title ID.
3. Lanzar Intent.ACTION_CREATE_DOCUMENT con MIME application/zip.
4. Copiar el ZIP al URI elegido usando ContentResolver.openOutputStream(); no solicitar permisos generales de almacenamiento.
5. Incluir un manifiesto con title ID, cantidad, nombres, tamaños y hashes SHA-256; no incluir ROM, claves ni datos del juego.
6. En PC, validar el ZIP y extraer solo los archivos .glslc esperados al directorio de captura local.
7. Añadir pruebas unitarias para ZIP/manifest y una prueba manual de exportación en Android 11.

La fuente del helper y el patcher están versionados. El selector conserva el title ID en preferencias para sobrevivir a la recreación de Activity; cancelación, ausencia de capturas, proveedor sin escritura y errores de escritura se manejan sin borrar el documento elegido. La compilación Java fijada y la prueba SAF real todavía están pendientes.

## Estado actualizado\n\n- [x] Helper SAF limitado al title ID Crash y a los dos nombres GLSLC exactos.\n- [x] Patcher anclado al commit y blob SHA upstream.\n- [x] Validador ZIP/manifest y extracción local con prevalidación de conflictos, temporales únicos y reemplazo atómico.\n- [x] Pruebas sintéticas de exportación, hashes, cabeceras y seguridad de extracción.\n- [ ] Compilación Java contra Android SDK 35.\n- [ ] Build del host Android ARM64.\n- [ ] Exportación SAF real desde Android y reutilización de capturas en build final.\n\n## Criterio de salida

El flujo queda resuelto únicamente cuando una build provisional genuina captura los shaders en Android, el usuario puede exportarlos por SAF sin ADB, el PC valida el ZIP y las capturas, y la build final con el perfil oficial pasa la comprobación de tablas. Hasta entonces el estado es: auditoría de código completada; implementación SAF pendiente.