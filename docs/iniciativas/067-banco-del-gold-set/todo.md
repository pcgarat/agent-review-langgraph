Última modificación: 2026-12-12 | Creado: 2026-12-12

# Todo: banco del gold set

## B0 Documento y runner

- [x] **B1** `EvalConfig` con estrategia, lote, herramientas, verificador, roster y modelo. La fábrica lee `recorded.json`; cualquier otra, `recorded-<nombre>.json`
- [x] **B2** `run_case` pasa `diff_strategy` y `batch_max_chars` a `build_graph` y al revisor. Los defectos no mueven el replay de la fábrica

## B1 Guardia

- [x] **B3** Compuertas: P0 ausente, trampa publicada, lote `failed`, medida inválida. Un test omite `token-en-bitacora` y la de P0 falla
- [x] **B4** `make eval` imprime las compuertas y sale 0. `STRICT=1` sale 1. `make ci` no lleva `STRICT`

## B2 Banco y búsqueda

- [x] **B5** `make eval-banco` cruza la fábrica y `auto`. Con el lote de 20 000 los cinco casos quedan en `grupos=0` y «mismo camino». `auto` no abre `recorded.json`
- [x] **B6** Si el prompt no casa, la celda es medida inválida y no hay recall
- [x] **B7** `make eval-buscar` sale con error y no llama al proveedor, con o sin `LLM_API_KEY`

## B3 Documentos

- [x] **B8** `docs/desarrollo.md`, `docs/arquitectura.md` y el índice cuentan el banco. Los diales de fábrica y la guía de `correctness` no cambian
- [x] **B9** El documento lleva el hash de la guía. La celda trae el veredicto de `compare()` contra la fábrica; la fábrica es `base` y una celda sin informe no tiene veredicto
