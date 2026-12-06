Última modificación: 2026-12-05 | Creado: 2026-12-05

# Tareas: estado de los contenedores

## S1 — Lectura y sección

- [x] **C1** `stack-status` lista solo su proyecto Compose y no reenvía el JSON de Docker.
- [x] **C2** `GET /api/stack` con sesión; sin URL o con el proceso caído, `available: false`.
- [x] **C3** Servidores pinta nombre, estado y explicación. La clave del gateway en salida 0 es «Hecho».
- [x] **C4** Compose: el socket del host solo lo monta `stack-status`. `web` no lo monta.
- [x] **C5** ADR-0051 y documentos vivos.

## S2 — Comprobación humana

- [ ] **C6** *(humana)* Con `make up`, abrir Despliegue → Servidores y ver cada contenedor con su estado. Parar uno y comprobar que la fila cambia sin recargar a mano.
