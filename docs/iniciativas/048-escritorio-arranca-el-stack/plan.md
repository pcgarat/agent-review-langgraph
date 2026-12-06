Última modificación: 2026-12-06 | Creado: 2026-12-06

# Plan: el escritorio arranca el resto

## Overview

Un corte de Compose, un fichero de secretos fuera de Postgres y la carpeta de
datos. El escritorio gana la sección Arranque. Los documentos vivos cuentan
el arranque que queda.

## Decisiones de implementación

- El argv de `stack-status` no recibe nada del cuerpo HTTP.
- `data/stack.env` se escribe en el mismo inode: es un bind de fichero.
- La copia de `pg_data` usa un contenedor efímero y `chown 70:70`.

## Orden y dependencias

1. Perfil, servicio `escritorio` y bind de Postgres.
2. `make up` y el fichero.
3. API y sección.
4. Prueba de migraciones y documentos.

## Checkpoints

- `make test T=tests/test_compose.py` y `tests/test_up.py`.
- `make test T=tests/test_stack_file.py` y el escritorio en tipo.
- `make docs-check`.

## Riesgos

Si `data/stack.env` no existe cuando Compose crea `web`, el bind falla.
`make up` lo crea antes de `docker compose up`.
