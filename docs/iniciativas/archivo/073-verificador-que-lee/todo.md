Última modificación: 2026-12-21 | Creado: 2026-12-12

# Tareas — El verificador lee antes de juzgar (073)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que
> cierra cada tarea.

## Bloque A — presupuesto propio

- [x] **VL1** Dial `verifier_budget_tokens` (grupo «Verificador», 800 000) y
      descripción nueva de `llm_budget_tokens_per_pr`: personas y
      orquestador, ya no el verificador.
- [x] **VL2** `VERIFY_KEY_PREFIX`, `build_budget(…, total=)` y
      `build_verifier` con su propio contador. `_BUDGET_SKIP_PREFIXES` salta
      `verify:`. `verify` deja de escribir `tokens_spent`.
- [x] **VL3** Constantes `UNREAD_NO_BUDGET`, `UNREAD_FAILED`,
      `UNREAD_NO_VERIFIER` y `could_not_read`. El fallo permanente del nodo
      usa `UNREAD_FAILED`.
- [x] **VL4** `LlmVerifier.verify` reserva y devuelve el primer turno antes
      del bucle; sin saldo, `unproven` con `UNREAD_NO_BUDGET` y sin llamada.
      Test con la review llena y el verificador vacío, y al revés.
- [x] **VL5** `docs/operacion.md` §2 (dial nuevo y el viejo),
      `docs/arquitectura.md` §3 (nodo `verify`) y §5 (clave
      `budget:verify:*`).

**Checkpoint A.** Los dos primeros criterios de hecho de la spec. `make test`
en verde.

## Bloque B — rutas abreviadas

- [x] **VL6** `resolve_cited(cita, rutas_del_diff)` pura, con sus tests: igual,
      sufijo único, dos candidatas, sin forma de ruta.
- [x] **VL7** `verify` resuelve antes de `_exists`; la cita literal que existe
      se conserva y la que no, se ignora. Test con `worker/main.py`,
      `/api/reviews/org/repo` y una ruta completa fuera del diff.

**Checkpoint B.** El tercer criterio de hecho. `make test` en verde.

## Bloque C — orden de candidatos

- [x] **VL8** `ranking.py`: `blocks` (anclas a cinco líneas o menos en el
      mismo fichero) y `rank_key` con y sin el escalón del veredicto. Tests
      del desempate.
- [x] **VL9** `_verification_candidates` ordena con `rank_key` sin veredicto;
      las personas del bloque salen de `finding_sources` y los grupos del
      merge.

**Checkpoint C.** Orden estable entre corridas. `make test` en verde.

## Bloque D — el gate

- [x] **VL10** `_validate_severity_gate` acepta `on_unverified: hold` y
      `degrade_to: step`; sin `degrade_to`, `step`.
- [x] **VL11** `decide(finding, unverified_cause=)`: `hold` da `DROP` con
      `gate:hold` salvo con un motivo de `could_not_read`, que degrada.
      `step` baja un escalón. Tests del motor.
- [x] **VL12** `apply_policy` pasa el motivo de `verifications`, o
      `UNREAD_NO_VERIFIER` si no hay puerto. Test de grafo: con `hold`, el
      `unproven` leído sigue en `merged` y no sale en el comentario ni en
      `fix_dispatch`; el de presupuesto sale degradado.
- [x] **VL13** `AUTONOMY_POLICY_FACTORY` con `degrade_to: step` como valor de
      fábrica de `autonomy_policy`; la semilla de la migración no cambia.
- [x] **VL14** ADR-0074 (extiende el 0024 con `hold` y `step`), su fila en
      `docs/adr/README.md`, `CONTEXT.md` (gate de severidad) y las claves de
      `severity_gate` en `docs/operacion.md`.

**Checkpoint D.** Los criterios de `hold` y `degrade` de la spec. `make test`
en verde.

## Bloque E — el aviso

- [x] **VL15** Una línea en el resumen si se agotó el presupuesto de las
      personas o el del verificador, con cuántos hallazgos quedaron sin
      verificar por presupuesto. Test del resumen.

**Checkpoint E.** El criterio del resumen. `make ci` en verde.

## Bloque H — el despliegue (persona)

- [x] **VL16** Publicar desde la ficha la política con
      `require_verified_for: [P0, P1, P2]`, `on_unverified: hold` y
      `degrade_to: step`, después de desplegar los bloques A–E. Publicada el
      2026-12-21 (revisión 44 de `panel_config`).

**Checkpoint H.** La primera review real después del cambio muestra lecturas
en `tool_usage.verify` y el gasto en `budget:verify`.

## Cierre

- [x] **VL17** Fila D36 fuera de `docs/arquitectura.md` §7,
      `docs/iniciativas/README.md` y `docs/arquitectura.md` §6 al día. La spec
      pasa a `implementada` al cerrar el bloque H.
