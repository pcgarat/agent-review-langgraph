# ADR-0046 — La política, los modelos, el perfil y la operación son diales

- **Estado:** Aceptado (los `bindings` del dial `models_registry` en el punto 2, sustituidos el 2026-12-07 por [ADR-0061](0061-un-solo-sitio-por-modelo.md): el modelo de cada rol es su dial)
- **Fecha:** 2026-12-05

Spec: [040](../iniciativas/archivo/040-la-interfaz-manda/spec.md) (D2, D5, D7–D10). Sustituye,
de [ADR-0031](0031-configuracion-desde-el-panel.md), el techo de autonomía del YAML
que el panel solo podía bajar; de [ADR-0003](0003-autonomia-como-politica-por-hallazgo.md),
que el techo global vive en `config/autonomy.yaml`; y de
[ADR-0015](0015-registro-declarativo-de-modelos.md), el registro en un fichero
(`MODELS_CONFIG`) y la vía de compatibilidad `LLM_*`. Completa
[ADR-0044](0044-los-diales-viven-en-la-base-de-datos.md) y
[ADR-0045](0045-lo-publicado-manda-en-cada-tramo.md).

## Contexto

Tras ADR-0045, lo publicado en la interfaz ya mandaba sobre el entorno y sobre la foto
de una review, pero seguía habiendo configuración que la interfaz no podía tocar: el
techo `max_autonomy` de `config/autonomy.yaml`, las reglas de la política, el registro
de modelos (`config/models.yaml`), el perfil del repo y los ajustes de operación del
entorno (reintentos, TTL, retención y los interruptores de Teams, sandbox y LLM). El
operador pidió que todo eso se decida desde la interfaz.

## Decisión

1. **`max_autonomy` es un dial** («Política»: `report`, `fix_with_approval`,
   `fix_auto`). Sustituye a `max_autonomy_override`. No hay techo en ningún fichero ni
   en el código: el valor publicado es el techo. `PolicyEngine` lo recibe por
   argumento; una política que aún traiga `max_autonomy` se ignora con un aviso, y
   publicarla se rechaza.
2. **Diales documento.** Un `DocumentDial` es un dial cuyo valor es un objeto. Hay tres:
   `autonomy_policy` (reglas, gate de severidad y `guards`), `models_registry`
   (proveedores, modelos y `bindings`) y `repo_profile`. Se publican como YAML o como
   objeto y el servidor los valida con el mismo cargador que leía el fichero; uno
   inválido responde `400` con el campo y, si no parsea, la línea.
3. **El registro no guarda claves.** `api_key` es vacía o una referencia `${VAR}` a un
   campo `Secret` de origen «tercero». La vía `LLM_MODEL`/`LLM_BASE_URL` y
   `MODELS_CONFIG` desaparecen: el registro sale siempre del dial. Un único
   `RegistryProvider` por proceso lo rehace cuando cambia el documento publicado.
4. **El perfil viaja en la petición.** El sandbox-runner y el fix-worker no leen
   Postgres: el worker sella el perfil publicado en cada wave (`FixJob.profile`) y el
   fix-worker lo reenvía en `POST /verify`, igual que los techos del CLI en `POST /run`.
5. **Diales de «Operación».** `max_fix_lines`, `max_fix_attempts_job`, `fix_delivery`,
   `max_review_attempts`, `decision_ttl_s`, `checkpoint_retention_days` y
   `node_retry_*` se leen de lo publicado en cada job o en cada ciclo de poda.
   `max_fix_attempts_job` llega al fix-worker dentro del job.
6. **Interruptores en caliente.** `teams_enabled`, `sandbox_enabled` y
   `llm_reviewer_enabled` son diales. El arranque ya no los mira: una integración se
   exige si el entorno declara alguno de sus secretos (fail-closed si está a medias).
   El worker anuncia qué falta para cada una (`integrations` en
   `reviews:worker:engines`) y el panel rechaza con `400` encender una incompleta.
7. **Migraciones `0003`–`0007`** siembran lo efectivo el 2026-12-05, escrito en la
   propia migración: `max_autonomy=report`, los valores de Operación de
   `secrets/dev.env` y el contenido de los tres ficheros. Los ficheros
   (`config/autonomy.yaml`, `config/models.yaml`, `config/repo_profile.*.yaml`) y las
   variables `AUTONOMY_CONFIG`, `MODELS_CONFIG`, `REPO_PROFILE_CONFIG`, `LLM_MODEL` y
   `LLM_BASE_URL` se retiran; `Settings` las ignora con aviso.

## Consecuencias

- Quien puede publicar en la interfaz puede pasar a `fix_auto`, cambiar de modelo o
  de proveedor y cambiar las órdenes que el sandbox ejecuta. Queda registrado en
  `panel_config_history` con su actor. Es lo que se pidió (040, pregunta 3).
- Cambiar una regla de la política o un modelo ya no reinicia nada.
- Un job de fix encolado antes de este cambio, sin perfil, se verifica con el perfil de
  fábrica y lo avisa en el log.
- Apagar el sandbox no detiene una wave ya encolada; la siguiente no se produce.
- Los tests que leían los YAML usan copias en `tests/fixtures/`.

## Alternativas descartadas

- **Formularios por campo para la política y los modelos.** Listas anidadas con
  reglas y proveedores: mucho código de interfaz para lo que un editor YAML validado
  resuelve igual.
- **Dejar un tope mínimo de autonomía en el código.** El operador lo descartó.
- **Que el sandbox-runner lea Postgres.** Le daría acceso a toda la configuración a un
  proceso que ejecuta código del PR.
- **Mantener la vía `LLM_*` como compatibilidad.** Dos fuentes para el modelo de un
  rol, que es lo que esta iniciativa quita.
