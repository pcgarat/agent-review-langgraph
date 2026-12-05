Última modificación: 2026-12-05 | Creado: 2026-12-05

# Tareas: usuarios del panel

## Cuentas

- [x] **U1** Migración `0014`, hash `scrypt` y almacén en memoria y Postgres
- [x] **U2** `GET/POST /api/setup`, `POST /api/session` con nombre y contraseña, `DELETE` que borra la fila, `POST /api/users`
- [x] **U3** Retirar `PANEL_SESSION_SECRET`, `PANEL_SESSION_USER` y `PANEL_SESSION_ROLE` del modelo, de compose y de `make up`

## Entrada

- [x] **U4** El panel y el escritorio muestran el alta si no hay usuarios, y el login si los hay
- [x] **U5** Comando `python -m agent_review.panel_password` para reponer una clave por stdin

## Cierre

- [x] **U6** Operación, el glosario y ADR-0053 describen la entrada nueva
