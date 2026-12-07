# ADR-0045 — Lo publicado manda en cada tramo y no hay candado del despliegue

- **Estado:** Aceptado
- **Fecha:** 2026-12-05

Spec: [040](../iniciativas/archivo/040-la-interfaz-manda/spec.md) (D1, D3, D4). Sustituye
[ADR-0044](0044-los-diales-viven-en-la-base-de-datos.md) §5 (el candado), y de
[ADR-0031](0031-configuracion-desde-el-panel.md) el candado y «un hilo ya empezado usa
la foto de su checkpoint». Matiza [ADR-0042](0042-motor-y-modelo-por-review.md) §2: el
motor y los modelos siguen fijos por review, pero `repin_dials` desaparece.

## Contexto

Tras ADR-0044 el entorno ya no da el valor de ningún dial, pero lo publicado todavía
podía perder de dos formas. `PANEL_CONFIG_LOCK` impedía cambiar un dial desde la
interfaz. Y una review reanudada o reintentada sin `repin_dials` seguía con la foto
con la que empezó, aunque se hubiera publicado otra cosa. El operador pidió que lo que
publica en la interfaz mande sobre todo.

## Decisión

1. **No hay candado.** `PANEL_CONFIG_LOCK` se retira. Si sigue en el entorno o en el
   `.env`, `Settings` la ignora y avisa una vez en el log (`RETIRED_VARIABLES`).
   `make env-check` la rechaza. `/api/config` deja de devolver `locked`.
2. **Cada tramo usa lo publicado.** Cada vez que el worker toma un job (nuevo,
   reanudado tras una pausa o reintentado) monta los diales desde la revisión
   publicada y la escribe en `dial_snapshot`. `repin_dials` se retira; un job encolado
   que aún lo traiga se acepta y el campo se ignora.
3. **Salvo motor y modelos.** Si el hilo ya existe, `engine` y `models` de su foto se
   copian sobre lo publicado (`review_engine`, `claude_model`, `llm_model_<rol>`). El
   checkpoint de un motor no se reanuda con el grafo del otro, y las personas y el
   verificador juzgan con los modelos con los que empezaron.
4. **La foto guarda los tramos.** `dial_snapshot.segments` lista `{revision, at}` de
   cada tramo (los 50 últimos). La ficha (`GET /api/reviews/{key}`) los devuelve en
   `dial_segments`, con `dial_revision_changed`, y `pinned_drift` avisa cuando una
   review que aún puede correr tiene otro motor u otros modelos que lo publicado.

## Consecuencias

- Publicar un dial cambia también las reviews aparcadas, en pausa o en reintento a
  partir de su siguiente tramo. Un reintento puede correr con otro presupuesto que el
  primer intento.
- Para cambiar el motor o los modelos de una review empezada hay que relanzarla.
- Una pausa se reanuda con `Command(resume=…, update={"dial_snapshot": …})`, no con
  `update_state` sobre el hilo pausado.

## Alternativas descartadas

- **Mantener `repin_dials` como opción.** Dejaría dos comportamientos, y el que no
  usa lo publicado es justo el que se quiere quitar.
- **Cambiar también el motor en un hilo empezado.** El checkpoint de `llm` no se puede
  reanudar con el grafo de `claude` ni al revés.
- **Abortar el arranque si queda `PANEL_CONFIG_LOCK`.** Rompería un `.env` viejo por
  algo que ya no tiene efecto, igual que en ADR-0044.
