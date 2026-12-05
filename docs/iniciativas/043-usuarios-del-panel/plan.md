Última modificación: 2026-12-05 | Creado: 2026-12-05

# Plan: usuarios del panel

## Overview

Sustituir el token compartido por cuentas en Postgres y una cookie que es un id
de sesión. El panel y el escritorio leen `GET /api/setup` para decidir si el
formulario crea al primer operador o pide entrar. El alta de más usuarios queda
en `POST /api/users`, sin pantalla.

## Decisiones de implementación

- El almacén tiene dos adaptadores con la misma forma: memoria para los tests y
  Postgres en el proceso `web`. El modo relajado no se conserva.
- La migración `0014` crea las tablas y retira del documento los diales
  `panel_session_user` y `panel_session_role`. El disparador que conserva claves
  ausentes se desactiva solo para ese `UPDATE`.
- `scrypt` usa `maxmem` de 64 MiB porque el límite por defecto de OpenSSL se
  queda corto con `n=2**15`.
- Los tests instalan una semilla (ana operador, leo lector) una vez y la copian
  por test, sin volver a hashear.

## Orden y dependencias

1. Tablas, hash y almacén.
2. Endpoints y cookie.
3. Retirada del secreto del modelo, de compose y de `make up`.
4. Formularios del panel y del escritorio.
5. Documentos vivos.

## Checkpoints

- Tras el almacén y los endpoints, `tests/test_web_session.py` y
  `tests/test_accounts.py`.
- Al final, la suite del panel y `make docs-check`.

## Riesgos

Un test que entraba sin cabecera porque no había secreto pasa a `401`. El
cliente de prueba manda la sesión de ana cuando el test no pone otra cabecera.
Los que comprueban el `401` usan un cliente sin esa cabecera.
