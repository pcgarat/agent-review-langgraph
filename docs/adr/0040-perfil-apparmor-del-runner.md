# ADR-0040 — `claude-runner` lleva un perfil AppArmor propio, no `unconfined`

- **Estado:** Aceptado (punto 3, el `sudo`, sustituido por [ADR-0057](0057-apparmor-sin-sudo.md): el perfil se instala y se carga desde un contenedor con `MAC_ADMIN`)
- **Fecha:** 2026-12-02
- **Corrección:** 2026-12-03 — `make claude`, `make panel-claude` y `make bootstrap` ya no existen. `make up` ejecuta el mismo script antes de levantar el sistema, y el perfil hace falta siempre porque `claude-runner` arranca siempre ([ADR-0041](0041-el-sistema-arranca-entero.md)). `make apparmor` se conserva.

## Contexto

[ADR-0033](0033-skill-fuera-del-nucleo.md) quitó al contenedor de `claude-runner` el
seccomp y el AppArmor por defecto de Docker (`seccomp=unconfined`,
`apparmor=unconfined`) para que `bwrap` pudiera crear el user namespace del sandbox
de `Bash`.

En un host Ubuntu ≥ 23.10 eso no basta. Ubuntu trae
`/etc/apparmor.d/bwrap-userns-restrict`: un perfil `bwrap` que se engancha **por
ruta** a `/usr/bin/bwrap`, y que pasa a todo lo que `bwrap` ejecuta a
`unpriv_bwrap`, con `audit deny capability`. Un proceso `unconfined` del contenedor
que ejecuta `/usr/bin/bwrap` cae en ese perfil, porque la ruta dentro del contenedor
es la misma. El sandbox de Claude Code ejecuta, dentro de `bwrap`, un
`apply-seccomp` que crea otro user namespace. Sin capacidades no puede escribir
`setgroups` ni `uid_map`:

```
apply-seccomp: write /proc/self/setgroups (nested userns is capability-restricted;
caller must provide CAP_SYS_ADMIN): Permission denied
```

Cada `Bash` falla, la skill no puede hacer el `git diff` de la base y la review
acaba en la DLQ con «Stdout de Claude invalido». El kernel lo deja en el log como
`apparmor="DENIED" operation="capable" profile="unpriv_bwrap" capname="sys_admin"`.

## Decisión

1. El servicio lleva `apparmor=agent-review-claude-runner`. El seccomp sigue
   `unconfined` (ADR-0033).
2. El perfil vive versionado en `config/apparmor/agent-review-claude-runner`. Da lo
   mismo que tenía el contenedor con `unconfined` (capacidades, ficheros, red,
   montajes, user namespaces), pero ejecuta con `ix`: lo que el contenedor lanza
   hereda este perfil, y el perfil `bwrap` del host no llega a engancharse.
3. `make apparmor` (`scripts/apparmor-claude-runner.sh`) lo instala en
   `/etc/apparmor.d/` y lo carga con `apparmor_parser -r` si falta o cambió; pide
   `sudo` solo entonces. `make claude` y `make panel-claude` dependen de ese
   objetivo. `make bootstrap` avisa si falta.
4. En un host sin AppArmor (macOS, Fedora con SELinux) Docker ignora la opción y
   el script no hace nada.

## Consecuencias

- Un host con AppArmor necesita el perfil cargado antes de levantar el perfil
  `claude`. Si falta, Docker no arranca el contenedor. Un despliegue que no use el
  Makefile tiene que instalarlo igual.
- El contenedor no queda más abierto que con `unconfined`: el perfil concede lo
  mismo. Sigue sin ser la jaula de `Bash` (ADR-0033).
- `apparmor_parser` lo vuelve a cargar al arrancar el host, porque vive en
  `/etc/apparmor.d/`.
- Cambiar el perfil en el repo es volver a ejecutar `make apparmor`, que lo detecta
  comparando el fichero.

## Alternativas descartadas

- **`sysctl kernel.apparmor_restrict_unprivileged_userns=0`.** No lo arregla: el
  perfil `bwrap` se engancha por ruta igualmente. Además, abre todo el host.
- **Desactivar `bwrap-userns-restrict` con `aa-disable`.** Funciona, pero quita la
  protección a cualquier `bwrap` del host, no solo a este contenedor.
- **Un perfil `flags=(unconfined)` con `userns,`.** Con él, ejecutar
  `/usr/bin/bwrap` sigue enganchando el perfil de Ubuntu: se probó y falla igual.
- **Un perfil reducido a lo que pide el sandbox.** Mismo motivo que en ADR-0033: se
  rompe en cuanto el sandbox pide algo que no está listado, y el cierre de `Bash` es
  el sandbox del CLI.
- **`cap_add: SYS_ADMIN` en el contenedor.** El hijo corre como `nobody`
  ([ADR-0035](0035-el-hijo-del-runner-no-es-root.md)) y no hereda la capacidad; la
  que falta es la del user namespace, y esa la quita AppArmor.
