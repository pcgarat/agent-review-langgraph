Última modificación: 2026-12-12 | Creado: 2026-12-12

# Todo: corridas del gold set

## C1 Dominio

- [x] **T1** Atribución, hash del código, conclusión y almacén en memoria. La migración 23 crea `eval_runs` y `eval_run_cases`

## C2 Medir

- [x] **T2** `make eval` y `make eval-banco` guardan la corrida si Postgres responde, y salen igual si no
- [x] **T3** `eval_score` puntúa `merged` con el matcher y atribuye cada etiqueta

## C3 Escritorio

- [x] **T4** El lanzamiento abre la corrida, el job lleva `eval_run_id` y el worker cierra la celda al terminar o al caer en la DLQ
- [x] **T5** `GET /api/eval-runs` y `GET /api/eval-runs/{id}`
- [x] **T6** El panel Evaluaciones lista la corrida y una celda abre la ficha

## C4 Documentos

- [x] **T7** ADR-0071, la enmienda de ADR-0064, y los documentos vivos
