# Matriz de compatibilidad — Motorola Moto G20

## Hardware de referencia

- SoC: Unisoc T700.
- GPU declarada: Arm Mali-G52 MP1 (Bifrost v7).
- RAM física de referencia: 4 GB.
- Android de fábrica: Android 11; confirmar versión instalada y parche actual.
- ABI esperado: ARM64, confirmar mediante ADB.

No usar esta ficha como prueba de que el driver Vulkan o el runtime funcionan. El modelo exacto de GPU, el kernel y el kbase UAPI deben leerse del teléfono.

## Bloqueos conocidos antes de probar

1. Peanuts Native documenta Android 13+, Snapdragon/Adreno, Vulkan 1.3 y 12 GB como baseline soportada. G20 queda fuera.
2. La documentación de Peanuts Native explica que en Mali el driver de sistema puede carecer de placed memory maps; sin ellos el juego puede quedar en negro aunque el proceso siga ejecutándose.
3. PanVK para Android documenta la familia Mali-G52 y pruebas en G52 MC2, pero el G20 MP1 y su combinación Unisoc/kbase no aparecen como dispositivo validado.
4. PanVK Bifrost v7 presenta limitaciones de funciones Vulkan; el perfil Crash contiene un shader de geometría.
5. El límite de 4 GB exige medir el pico del proceso y la memoria disponible durante la preparación y el juego.

## Captura de datos por ADB

Ejecutar en un equipo con Android Platform Tools:

```sh
adb shell getprop ro.product.model
adb shell getprop ro.build.version.release
adb shell getprop ro.build.version.sdk
adb shell getprop ro.product.cpu.abi
adb shell getprop ro.soc.model
adb shell getprop ro.hardware
adb shell cat /proc/meminfo
adb shell cat /sys/class/misc/mali0/device/gpuinfo
adb shell dumpsys SurfaceFlinger
```

El último nodo puede no ser legible en todos los firmwares. No rootear ni modificar el kernel para conseguir el primer diagnóstico.

## Pruebas gráficas

1. Ejecutar PanProbe de la versión compatible con el driver elegido.
2. Guardar resultado completo, driverInfo, GPU ID y log.
3. Probar Vulkan del sistema y PanVK por separado.
4. Verificar el driver realmente cargado desde el log del runtime.
5. Comprobar extensiones, formatos, BCn, memoria colocada y presentación.
6. Probar compilación del shader de geometría de Crash.
7. Hacer pruebas de 10–20 minutos y repetir en frío y caliente.

Un resultado 41/41 en PanProbe es una buena señal, no prueba de compatibilidad del juego.

## Criterios

| Gate | Pasa cuando |
|---|---|
| Android | El runtime puede instalarse y abrirse en la versión real del G20 |
| ABI | Se ejecuta ARM64 sin bibliotecas faltantes |
| Vulkan | Se crea dispositivo con las extensiones requeridas |
| Driver | El log confirma PanVK o el driver elegido, no fallback silencioso |
| Memory maps | Readiness y prueba de render confirman placed maps funcionales |
| Texturas | Formatos del juego se cargan sin corrupción ni OOM |
| Shaders | Los shaders del perfil se traducen/compilan, incluido geometry |
| Presentación | Se muestra una escena real sin pantalla negra |
| Memoria | No hay OOM ni cierre por presión de memoria |
| Rendimiento | Se mide el frame pacing durante una sesión prolongada |

## Resultado esperado

Completar esta matriz con fecha, versión del APK, driver, PanProbe, logs y mediciones. No escribir "compatible" sin adjuntar la evidencia.
