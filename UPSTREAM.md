# Fuentes upstream

| Componente | Repositorio / revisión | Uso |
|---|---|---|
| Horizon Android 0.7.8 | https://github.com/horizon-rust/horizon - commit 68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29 (runtime label 0.7.8; no official tag claimed) | Runtime objetivo |
| Horizon actual | https://github.com/horizon-rust/horizon — commit c4e44c1e0df785373572a479a9adb4fb99eff7fb | Referencia del cargador |
| Simple Voice Chat | https://github.com/Sparticle62ops/horizon-simple-voice-chat — árbol main b3bf3b792a04f8053dfcf22ed1e5f879227e6c89 | Referencia opcional de protocolo/procedencia; no copiar código sin verificar licencia |
| Horizon mixins | https://github.com/horizon-rust/horizon-mixins | Dependencia de mixins |

## Revisiones requeridas por el mod actual
- Horizon revision: 3fb4c3138e0c5d8fdd2fdb555cf31368e8897497
- horizon-mixins revision: d9c83d7096b7ea5b83678da2efdfd6161f74997e
- Horizon build script referencia horizon-mixins: ddd9700b21997c95d95ac6ee5ecafe3830cf622a

## Límite
Los manifiestos de Simple Voice Chat son referencias opcionales. La implementación local se declara clean-room en su README, pero el README remite a un archivo LICENSE que no está presente; no se considera auditada ni habilitada para reutilización hasta resolver esa evidencia de licencia.

## Horizon 0.7.8 vendorizado

El arbol base de Horizon Android 0.7.8 se fija en el repositorio oficial `https://github.com/horizon-rust/horizon`, commit `68a2c4dd1b9a9e511ad3758a79ab772b6f9e5b29` (etiqueta de version de runtime; no se afirma que exista un tag oficial). La copia de trabajo vendorizada `upstream/horizon-078/` incluye las adaptaciones del port y conserva el LICENSE upstream.

La identidad verificable de la copia local está fijada en
`patches/horizon-078/android5-upstream-vendor.json`: upstream tree `b7d09a67bb39b52ae14643e753e0982767c293a0`, vendored port snapshot tree `64d7939195d7f6c57f69377193440eeee9e62b4c`, 4.579 archivos rastreados; el snapshot incluye 68 archivos upstream modificados por el port y 50 archivos propios. `.gitmodules` contiene únicamente
`sources/jade-horizon`; los workflows deben consumir el árbol vendorizado con
rutas desde el repositorio principal, no ejecutar `git submodule update` ni
`git -C upstream/horizon-078` como si fuera un checkout independiente.
