Última modificación: 2026-12-07 | Creado: 2026-12-05

# Todo: reinicio de un servicio

## R1 — El verbo

- [x] **R1** `POST /stack/{servicio}/restart` en `stack-status`, lista blanca
  y el contenedor que corre.
  - `src/agent_review/stack_status/`, `tests/test_stack_status.py`.

## R2 — El proxy

- [x] **R2** `POST /api/stack/{servicio}/restart`: operador, `404` y `502`.
  El socket no entra en `web`. El montaje deja de ser de solo lectura.
  - `src/agent_review/web/stack.py`, `docker-compose.yml`, `tests/test_compose.py`.

## R3 — El botón

- [x] **R3** Reiniciar en la fila, con confirmación. El ejemplo no llama.
  - `escritorio/src/panels/ServersSection.tsx`, `escritorio/src/config/servers.ts`.

## R4 — Comprobarlo en marcha

- [x] **R4** *(humana)* Con `make up`, reiniciar el worker desde Servidores y
  ver que vuelve. No tocar Postgres ni el panel.
