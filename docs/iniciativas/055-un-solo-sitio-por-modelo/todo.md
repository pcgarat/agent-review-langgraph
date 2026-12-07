Última modificación: 2026-12-07 | Creado: 2026-12-07

# Todo: un solo sitio para el modelo de cada rol

El diseño está en [`spec.md`](spec.md); el orden, en [`plan.md`](plan.md).
La 056 no tiene tarea aquí.

## Bloque 1 — Contrato y registro (checkpoint C1)

- [x] **US1** `ModelsConfig` rechaza `bindings` con un mensaje que nombra la migración `0017` y Nodos. `resolve_roles(dials)` sustituye a `resolve_bindings`: vacío y `off` son `None`, y no mira el registro
- [x] **US2** `ModelRegistry` guarda el mapa en la instancia. `from_settings` lo llena con los diales. `for_review` sustituye a `with_bindings`, comparte la caché y rechaza un modelo ausente, uno que no es `chat` y un verificador con el modelo de una persona. `model_for` y `probe` leen el mapa. La clave de `RegistryProvider` incluye los diales de rol

Checkpoint C1: `pytest` de `test_models_config` y `test_models_registry` en verde.

## Bloque 2 — Lectores (checkpoint C2)

- [x] **US3** `engines.py`: `resolve_models` y `pinned_choice` dejan de recibir el YAML. Un hilo anterior a 036 usa el último `bindings` del historial (si no queda, los diales publicados). `check_choice` exige al menos una persona con el motor `llm` y ya no lee `bindings`. El anuncio no lleva `bindings`
- [x] **US4** El worker sondea los modelos de los diales. Sin ninguno, no sondea y el arranque lo dice. Un rol activo con un modelo que no está en el registro es fatal. `_review_runtime` monta con `for_review`
- [x] **US5** `pinned_drift` compara con el dial. Vacío es «sin modelo». Desaparece la lectura de `bindings` del anuncio
- [x] **US6** La SPA etiqueta el vacío como «sin modelo». El escritorio no pinta el modelo heredado. Los tipos del anuncio pierden `bindings`

Checkpoint C2: `pytest` de `test_engines`, `test_engines_worker`, `test_worker`, `test_web_review_detail` y `test_diales_operacion` en verde.

## Bloque 3 — Migración, fábrica y documentos (checkpoint C3)

- [x] **US7** Migración `0017`: copia cada binding a su dial vacío y quita la clave, en una revisión. Si no hay `bindings`, no escribe. `models_registry_factory()` no la trae. El default de `llm_model_correctness`, `llm_model_fixer` y `llm_model_verifier` pasa a ser el de la siembra. `scripts/status.py` lista diales
- [x] **US8** ADR-0061 con D1 y D2. Nota fechada en ADR-0015, ADR-0042 y ADR-0046. `CONTEXT.md`, `docs/arquitectura.md`, `docs/operacion.md` y `docs/desarrollo.md` describen el registro sin `bindings` y el dial vacío como rol sin modelo. **Binding** se queda con la nota «retirado en 055»

Checkpoint C3: `make ci` y `make docs-check` en verde. El *gold set* no se regraba.
