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
- [ ] **SS12** *(humana)* En un host sin el perfil instalado, `make up` sin contraseña y `claude-runner` en `enforce`
