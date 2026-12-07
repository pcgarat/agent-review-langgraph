Última modificación: 2026-12-07 | Creado: 2026-12-07

# Tareas: arrancar sin sudo

## AppArmor desde un contenedor

Checkpoint: `make test T=tests/test_apparmor.py` y una copia del perfil cargada y
borrada sin sudo.

- [x] **SS1** `image/apparmor/Dockerfile`: `ubuntu:24.04` con `apparmor`
- [x] **SS2** `scripts/apparmor-claude-runner.sh` instala y carga desde el contenedor (D1, D2); rootless y fallos dan las órdenes de sudo
- [x] **SS3** `bootstrap-env.sh` y `make apparmor` dejan de decir «pide sudo»

## `data/` y `var/` sin root

Checkpoint: `make test T=tests/test_compose.py` y `tests/test_stack_file.py`.

- [x] **SS4** `data/.gitkeep` y `var/.gitkeep` versionados; `.gitignore` con `data/*` y `var/*`
- [x] **SS5** `web` monta `./data` en `/var/desk`
- [x] **SS6** `web` crea `stack.env` al arrancar si falta, 0600 y del dueño de la carpeta (D4)

## `make permisos`

Checkpoint: `make test T=tests/test_up.py`.

- [x] **SS7** `make permisos` devuelve lo que es de root en `var/` y `data/`, salvo `data/postgres` (D7)
- [x] **SS8** `make up` para si `data/` o `var/` son de root y propone `make permisos`

## Cierre

Checkpoint: `make docs-check` y `make ci`.

- [x] **SS9** ADR nuevo que sustituye el punto 3 de ADR-0040 (D6)
- [x] **SS10** Documentos vivos: `operacion.md` §1 y §2, `arquitectura.md` §5, `desarrollo.md` §4, precisión en ADR-0056
- [x] **SS11** Prueba en este host: copia del perfil, `make permisos` y `find . -user root`
- [x] **SS12** *(humana)* En un host sin el perfil instalado, `make up` sin contraseña y `claude-runner` en `enforce`

## Revisión

Checkpoint: `make ci`.

- [x] **SS13** `write_file` da el fichero al dueño de la carpeta cuando lo crea, también al guardar desde Arranque; si el `chown` falla, lo avisa sin decir que no se creó
- [x] **SS14** Marca de fábrica en el `stack.env` que crea `web`: `make up` importa encima lo cifrado
- [x] **SS15** `make up` y `make permisos` distinguen una carpeta `stack.env` vacía de una con contenido, y la dicen una sola vez
- [x] **SS16** `apparmor-claude-runner.sh` sin `grep -q` detrás de una tubería con `pipefail`
- [x] **SS17** Operación §1: actualizar un clon anterior a la 051 con `var/` de root
