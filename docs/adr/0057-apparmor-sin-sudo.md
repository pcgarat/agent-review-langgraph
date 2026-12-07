# ADR-0057 — El perfil AppArmor se carga desde un contenedor, sin sudo

- **Estado:** Aceptado
- **Fecha:** 2026-12-07

Sustituye el punto 3 de [ADR-0040](0040-perfil-apparmor-del-runner.md) (el
`sudo`). Los puntos 1, 2 y 4 siguen como allí.

## Contexto

`make up` pedía `sudo` en una máquina recién clonada y cada vez que cambiaba el
perfil de `claude-runner`: lo copiaba a `/etc/apparmor.d/` y lo cargaba con
`apparmor_parser -r`. Quien está en el grupo `docker` ya puede hacer como root
todo lo que hacía ese `sudo`, así que la contraseña no protegía nada: solo
cortaba el arranque ([051](../iniciativas/archivo/051-arranque-sin-sudo/spec.md)).

Se probó en Ubuntu 24.04 con Docker 29: un contenedor con solo `MAC_ADMIN` y
`apparmor=unconfined`, con `/sys/kernel/security` y `/etc/apparmor.d` del host
montados, escribe el perfil y lo deja cargado en el kernel del host. Un
contenedor arranca después con él en modo `enforce`.

## Decisión

1. `scripts/apparmor-claude-runner.sh` comprueba desde el host, sin privilegios,
   si el host tiene AppArmor, si `/etc/apparmor.d/agent-review-claude-runner`
   coincide con el del repo y si el perfil está cargado. Solo si falta algo
   lanza el contenedor.
2. El contenedor usa la imagen `agent-review-apparmor:local`
   (`image/apparmor/Dockerfile`: `ubuntu:24.04` con `apparmor`). La construye el
   script, solo cuando tiene que instalar, y Docker la guarda en caché.
3. La orden es fija: compila sin cargar (`apparmor_parser -Q -K`) y, si compila,
   instala con `install -m 644` y carga con `apparmor_parser -r -K`. Lleva
   `--cap-drop ALL --cap-add MAC_ADMIN`, `apparmor=unconfined`,
   `no-new-privileges` y `--network none`. No usa `--privileged`. El
   `/etc/apparmor.d` del host va en el mismo sitio, así los `include` del perfil
   resuelven contra el host, como con `sudo`.
4. Con Docker rootless, o si el contenedor falla, el script sale con error y
   dice las dos órdenes de `sudo` equivalentes. Es el único sitio del script que
   nombra `sudo`.

## Consecuencias

- `make up` y `make apparmor` no piden contraseña. Instalar Docker y entrar en
  el grupo `docker` sigue pidiendo sudo, una vez por máquina y fuera del repo.
- Un perfil que no compila deja `/etc/apparmor.d/` como estaba.
- La primera instalación baja `ubuntu:24.04` y el paquete `apparmor`: necesita
  red una vez.
- La imagen no sigue la versión de AppArmor del host. `apparmor_parser` compila
  contra lo que el kernel declara en `/sys/kernel/security/apparmor/features`, y
  la compilación previa para un perfil que esta versión no entienda.
- El perfil sigue en `/etc/apparmor.d/` y el host lo vuelve a cargar al
  reiniciar, como antes.

## Alternativas descartadas

- **`--privileged`.** Funciona, pero da todas las capacidades y todos los
  dispositivos para algo que necesita una.
- **Instalar `apparmor` en cada ejecución** sobre una imagen base. Necesita red
  y unos 10 s cada vez, y más capacidades para `apt`.
- **Una imagen por versión de Ubuntu.** No sirve a un host que no sea Ubuntu, y
  cada imagen habría que mantenerla.
- **Que lo cargue `stack-status` o el escritorio.** `make up` lo carga antes de
  levantar nada; darle a un servicio que siempre está en marcha `MAC_ADMIN` sería
  dejarle abierto el kernel.
