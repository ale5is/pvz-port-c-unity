# Flujo de captura GLSLC de Crash NST sin Mac ni conexión ADB

## Por qué hace falta

Crash NST compila dos shaders de película en tiempo de ejecución con su propio GLSLC. El perfil oficial incluye esos shaders en sus tablas, por lo que una build Android normal en Windows/Linux se detiene si no encuentra las capturas que normalmente produce la build Mac.

Los nombres publicados por el perfil son:
- `5bd75993ec1facc2.glslc` — vertex.
- `88e276f8d34c2fbc.glslc` — pixel.

El propio runtime Android guarda las capturas en `glslc_capture/` cuando el juego las compila. Por eso existe una ruta provisional: construir una primera APK desde una copia externa del perfil, ejecutar el juego y luego incorporar las capturas a la build final.

## Etapa A — preparar perfil provisional

1. Clonar DroidPlay Core en una carpeta local y fijarlo al commit indicado en `upstream.lock`.
2. Instalar los requisitos del empaquetador y comprobarlos con `python scripts/build_android_from_nsp.py --check`: Python y sus módulos (`lz4`, `capstone`, `fontTools`, `zbic`, `PySide6`, zstd), .NET SDK 10, Android SDK, NDK, CMake, build-tools, plataforma Android y JDK 17 o posterior. El preflight también comprueba que exista el ejecutable `adb` (`adb version`), pero no necesita un teléfono conectado ni ejecuta pruebas sobre él.
3. Crear la copia provisional fuera del checkout:

```bash
python3 ports/crash-nst-android/scripts/prepare_provisional_profile.py \
  --upstream-root /ruta/droidplay-core \
  --profile-root /ruta/crash-profiles
```

En Windows se usa `python` en vez de `python3`. El script copia el perfil completo, incluido `game.tsv`, las tablas de shaders y los parches. No copia la ROM ni claves. El perfil de salida debe quedar fuera de la carpeta del checkout upstream.

4. Compilar una primera APK sin instalarla automáticamente:

**PowerShell**
```powershell
.\ports\crash-nst-android\scripts\build_provisional_windows.ps1 `
  -UpstreamRoot "C:\\src\\droidplay-core" `
  -ProfileRoot "C:\\CrashNST\\profiles" `
  -GameFolder "D:\\Switch\\CrashNST" `
  -ProdKeys "D:\\Switch\\prod.keys"
```

**Linux**
```bash
bash ports/crash-nst-android/scripts/build_provisional_linux.sh \
  /ruta/droidplay-core /ruta/crash-profiles \
  /ruta/CarpetaNSP /ruta/prod.keys
```

La variable `DM_GAMES_FIRST=1` hace que DroidPlay use primero el perfil externo. Como no está dentro de `dm/games`, el empaquetador lo trata como provisional y no bloquea la primera build por las dos capturas Mac.

La primera APK puede tener elementos negros hasta que el juego compile los shaders. Eso es esperado en esta etapa; no es una release final.

## Etapa B — ejecutar y recuperar las capturas

1. Instalar la APK provisional. El empaquetador se ejecutó con `--no-push`, por lo que no instala la app ni copia los datos del juego; esa parte se hace con la instalación normal de DroidPlay o con transferencia manual de los archivos de juego.
2. Abrir Crash 1 y avanzar hasta la primera escena jugable. Los dos shaders de película se compilan antes del bumper de Activision.
3. El runtime guarda las capturas en la carpeta `glslc_capture` del juego. La ubicación de datos externa de la app sigue el patrón:

`Android/data/org.nxnative.android/files/games/0100D1B006744000/glslc_capture`

4. Copiar esa carpeta completa al PC mediante transferencia USB/MTP o un gestor de archivos que tenga acceso a los datos de la aplicación. No hace falta conectar el dispositivo por ADB ni leer características del teléfono; la transferencia se realiza por USB/MTP.
5. Verificar que existan los dos archivos indicados y que no estén vacíos.

Si Android 11 o el gestor de archivos bloquea el acceso a `Android/data`, el siguiente cambio será añadir una acción de exportación ZIP mediante el selector de documentos Android (SAF). No se recurrirá a subir la ROM ni las claves.

## Etapa C — build final con el perfil oficial

Usar el perfil registrado original, no la copia provisional. La variable `DM_GLSLC_CAPTURE` indica dónde están las capturas:

**PowerShell**
```powershell
.\ports\crash-nst-android\scripts\build_final_with_captures_windows.ps1 `
  -UpstreamRoot "C:\\src\\droidplay-core" `
  -GameFolder "D:\\Switch\\CrashNST" `
  -ProdKeys "D:\\Switch\\prod.keys" `
  -CaptureFolder "D:\\CrashNST\\glslc_capture"
```

**Linux**
```bash
bash ports/crash-nst-android/scripts/build_final_with_captures_linux.sh \
  /ruta/droidplay-core /ruta/CarpetaNSP \
  /ruta/prod.keys /ruta/glslc_capture
```

Los scripts verifican ambos archivos, eliminan cualquier selección de perfil provisional heredada y llaman al empaquetador con `--no-push`. Así se obtiene la APK final sin instalar ni copiar automáticamente al teléfono. El preflight exige que `adb` esté instalado, pero `--no-push` no necesita un dispositivo conectado.

## Protección de datos

- El dump, `prod.keys`, archivos extraídos, PAK/IGZ, películas, texturas y shaders permanecen localmente.
- No añadir ninguna captura a Git ni a GitHub Actions.
- La carpeta `glslc_capture` solo se utiliza desde el equipo local para generar el SPIR-V final.
- La APK provisional es de diagnóstico; no publicarla como release.
