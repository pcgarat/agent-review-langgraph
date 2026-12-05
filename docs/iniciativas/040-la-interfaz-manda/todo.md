Última modificación: 2026-12-05 | Creado: 2026-12-05

# Tareas: lo que se publica en la interfaz manda sobre todo

## B1 — Candado y foto

Checkpoint: `make test` en verde.

- [x] **IM1** Retirar `PANEL_CONFIG_LOCK`: se ignora con aviso; fuera `lock_names`,
  la rama `locked` y el campo `locked` de `/api/config`.
- [x] **IM2** `choose_document` devuelve lo publicado salvo `engine` y `models` del
  hilo; se retira `repin_dials`.
- [x] **IM3** La foto guarda un tramo por cada vez que se toma el job; la ficha avisa
  si motor o modelos difieren de lo publicado.
- [x] **IM4** Tests de IM1–IM3.

## B2 — Autonomía como dial

Checkpoint: `make test` en verde y `max_autonomy` efectivo `report` tras migrar.

- [x] **IM5** Dial `max_autonomy` en «Política»; se retira `max_autonomy_override`,
  `reject_if_cap_raised` y `_lower_cap`.
- [x] **IM6** Migración `0003_max_autonomy` con el valor efectivo escrito.
- [x] **IM7** `max_autonomy` sale de `config/autonomy.yaml`; la política lo recibe por
  argumento.

## B3 — Diales de Operación

Checkpoint: `make test` y `make env-check` en verde.

- [x] **IM8** Sección «Operación» con `MAX_FIX_LINES`, `MAX_FIX_ATTEMPTS_JOB`,
  `FIX_DELIVERY`, `MAX_REVIEW_ATTEMPTS`, `DECISION_TTL_S`,
  `CHECKPOINT_RETENTION_DAYS` y `NODE_RETRY_*` como diales.
- [x] **IM9** `TEAMS_ENABLED`, `SANDBOX_ENABLED` y `LLM_REVIEWER_ENABLED` como
  diales; los requisitos de arranque dependen de los secretos presentes; publicar
  `true` sin secretos responde `400`.
- [x] **IM10** Migración `0004_diales_de_operacion` y retirada de esas variables de
  `secrets/dev.env` y `docker-compose.yml`.

## B4 — Diales documento

Checkpoint: `make test` en verde sin los tres ficheros de `config/`.

- [x] **IM11** Marcador `DocumentDial` y validación con los cargadores existentes
  (que aceptan un `Mapping`).
- [x] **IM12** `autonomy_policy`: migración con el YAML de hoy y retirada de
  `config/autonomy.yaml` y `AUTONOMY_CONFIG`.
- [x] **IM13** `models_registry`: un único proveedor del registro; migración;
  referencias `${VAR}` validadas al publicar; retirada de `config/models.yaml` y
  `MODELS_CONFIG`.
- [x] **IM14** `repo_profile`: migración; retirada de `config/repo_profile.*.yaml` y
  `REPO_PROFILE_CONFIG`.

## B5 — Escritorio

Checkpoint: `make escritorio-check` en verde.

- [ ] **IM15** Sin estado bloqueado; sección «Operación»; selector de `max_autonomy`.
- [ ] **IM16** `YamlField` para los diales documento, con el error de línea del `400`.
- [ ] **IM17** Aviso en la ficha cuando una review corre con otro motor o modelo que
  lo publicado.

## B6 — Documentación y cierre

Checkpoint: `make ci` y `make docs-check` en verde.

- [ ] **IM18** Cierre de la documentación. Ya existen
  [ADR-0045](../../adr/0045-lo-publicado-manda-en-cada-tramo.md) (D1, D3, D4) y
  [ADR-0046](../../adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md) (D2,
  D5, D7–D10), con ADR-0003, ADR-0013, ADR-0015 y ADR-0031 marcados en lo que
  sustituyen, y los documentos vivos describen B1–B4. Queda, tras B5, contar el
  editor YAML del escritorio, quitar sus deudas de `docs/arquitectura.md` §7, pasar
  la spec a `implementada` y `make ci` en verde.
- [ ] **IM19** *(humana)* `make up` sobre el Postgres de desarrollo: las migraciones
  conservan lo de hoy, el escritorio enseña las secciones nuevas y publicar
  `max_autonomy` o un YAML cambia la siguiente review sin reiniciar.
