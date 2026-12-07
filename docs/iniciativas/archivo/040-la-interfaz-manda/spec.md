Última modificación: 2026-12-07 | Creado: 2026-12-05

# Lo que se publica en la interfaz manda sobre todo

> **Estado:** implementada
>
> **Implementada:** 2026-12-07. Lo publicado manda en cada tramo
> ([ADR-0045](../../../adr/0045-lo-publicado-manda-en-cada-tramo.md)) y el
> despliegue pasa a diales ([ADR-0046](../../../adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md)).
> Los diales documento se editan como YAML en los dos clientes y la ficha avisa
> cuando una review corre con otro motor o modelo.

La petición del 2026-12-05 dice: «quiero que lo que setee en la interfaz mande por
encima de todo». Tras [039](../039-diales-solo-en-base-de-datos/spec.md) el `.env`
ya no pisa ningún dial, pero quedan cuatro cosas que sí pueden imponerse a lo
publicado. El operador las ha elegido las cuatro.

## Objetivo

Hoy lo publicado en `/config` (o en el escritorio) puede perder frente a:

1. **El candado del despliegue.** `PANEL_CONFIG_LOCK` impide cambiar un dial desde la
   interfaz (`panel_config.document_for`, [ADR-0044](../../../adr/0044-los-diales-viven-en-la-base-de-datos.md) §5).
2. **El techo de `config/autonomy.yaml`.** `max_autonomy_override` no puede subir por
   encima de `max_autonomy` del YAML (`policy.engine.reject_if_cap_raised`).
3. **La foto por review.** Una review que se reanuda o se reintenta sin `repin_dials`
   sigue con los valores con los que empezó (`panel_config.choose_document`,
   [ADR-0031](../../../adr/0031-configuracion-desde-el-panel.md), [ADR-0042](../../../adr/0042-motor-y-modelo-por-review.md) §2).
4. **Ajustes que la interfaz no ve.** Viven en ficheros de despliegue o en el entorno,
   así que no se pueden cambiar desde ella.

Tras esta iniciativa, lo publicado es lo que usa el sistema: nada del despliegue lo
bloquea ni lo limita, y una review en curso usa lo publicado a partir de su siguiente
paso.

## No-objetivos

- Los secretos, las URLs, los puertos y los binarios se quedan en el entorno
  ([ADR-0013](../../../adr/0013-secretos-por-entorno-fail-closed.md)). La interfaz nunca
  los ve.
- Siguen las validaciones de **tipo y forma** (un entero es un entero, un modelo
  tiene que estar anunciado por el worker, queda al menos una persona encendida). No
  son una precedencia: rechazan un valor que no puede funcionar.
- No se cambia una review a mitad de un nodo. El cambio entra en el siguiente punto
  en el que el grafo lee lo publicado (D3).

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | Se retira `PANEL_CONFIG_LOCK`, junto con `lock_names`, el estado «lo fija el despliegue» y los controles `disabled` del panel y del escritorio. Si la variable sigue en el entorno, se ignora con un aviso, como un dial en 039 D1. | Un candado del despliegue es justo lo que se pide quitar. |
| D2 | `max_autonomy` deja de estar en `autonomy.yaml` y pasa a ser un dial (`max_autonomy`, sección «Política») que sustituye a `max_autonomy_override`. La migración `0003` lo siembra con `min(techo del YAML, override publicado)`, es decir con lo que hoy es efectivo. `reject_if_cap_raised` desaparece. El YAML conserva las reglas, el gate de severidad y los `guards`. | Un techo en el YAML y otro en la interfaz son dos fuentes. Con una sola, la interfaz puede subir y bajar. Sembrar lo efectivo hace que nada cambie al desplegar. |
| D3 | Cada vez que el worker toma un job (nuevo, reanudado o reintentado), monta los diales desde lo publicado y escribe la foto nueva. `repin_dials` deja de existir. La foto (`dial_snapshot`) solo sirve para que la ficha diga con qué valores corrió cada tramo. | «Aplicar ya en curso». Así es como funciona hoy un reintento con `repin`, y pasa a ser lo único que hay. |
| D4 | **Excepción a D3:** el **motor** y los **modelos** de una review que ya tiene hilo no cambian. El checkpoint de `llm` no se puede reanudar con el grafo de `claude`, y las personas y el verificador tienen que juzgar con los modelos con los que empezaron. Si lo publicado es distinto, el job termina con los suyos y la ficha lo marca: «Corre con `llm`; lo publicado es `claude`. Relanza para cambiar». | Respuesta a la pregunta 2. Es un límite de coherencia, no una precedencia, y queda a la vista. |
| D5 | Pasan a la interfaz **todos** los candidatos (pregunta 1). Cada uno sale de su fichero o del entorno y lo siembra una migración con su valor de hoy, igual que en 039 D3. Hay dos clases: **diales simples** (escalares) y **diales documento** (D7). | El mismo patrón que 039: al desplegar no cambia nada. |
| D7 | Tres **diales documento**: `autonomy_policy` (lo que queda de `autonomy.yaml`: `default_action`, `severity_gate`, `rules`, `guards`), `models_registry` (`config/models.yaml` entero) y `repo_profile` (el perfil del repo). Se guardan como un objeto en el documento de `panel_config`. El escritorio los edita como YAML, y el servidor los valida al publicar con el mismo cargador que hoy lee el fichero (`load_models_config`, el del perfil, el de la política). Uno inválido responde `400` con la línea. | Un editor de texto validado sirve para los tres sin construir formularios de listas anidadas. La validación es la misma que hoy, así que nada se publica si no arrancaría. |
| D8 | `models_registry` no guarda claves: `api_key` sigue siendo una referencia `${VAR}` a un secreto del entorno. Publicar una referencia que no resuelve responde `400`. | Los secretos no salen del entorno (no-objetivos). |
| D9 | Pasan a diales simples, en una sección nueva «Operación»: `MAX_FIX_LINES`, `MAX_FIX_ATTEMPTS_JOB`, `FIX_DELIVERY`, `MAX_REVIEW_ATTEMPTS`, `DECISION_TTL_S`, `CHECKPOINT_RETENTION_DAYS`, `NODE_RETRY_*`, `TEAMS_ENABLED`, `SANDBOX_ENABLED` y `LLM_REVIEWER_ENABLED`. Los tres interruptores dejan de decidir qué secretos exige el arranque: cada proceso monta la integración si sus secretos están, y publicar `true` sin ellos responde `400`. El worker los lee al tomar cada job. | Hoy esos interruptores solo se leen al arrancar (038 D6). Para que manden desde la interfaz, el proceso tiene que estar listo para ambos valores. |
| D10 | `config/autonomy.yaml`, `config/models.yaml` y `config/repo_profile.*.yaml` se retiran del repo y del montaje de Compose tras sembrarlos. `AUTONOMY_CONFIG`, `MODELS_CONFIG` y `REPO_PROFILE_CONFIG` se retiran del entorno. | Una sola fuente. Si se quedaran, alguien los editaría sin efecto. |
| D6 | Un ADR nuevo sustituye a ADR-0044 §5 (candado), a la parte de ADR-0031 sobre la foto fija por review y el techo de autonomía, y a la parte de ADR-0013/038 D6 según la cual los interruptores de integración son de arranque. ADR-0042 §2 sigue vigente para motor y modelos. | Un ADR aceptado no se reescribe. |

## Diseño o contrato

```mermaid
flowchart LR
  UI[panel / escritorio] -->|POST /config| PC[(panel_config)]
  PC -->|cada vez que se toma un job| W[worker]
  E[entorno<br/>solo secretos y conexión] --> W
```

- `GET /api/config` deja de devolver `locked`. `POST /config` ya no responde `400`
  con «lo fija el despliegue».
- El dial `max_autonomy` acepta `report`, `fix_with_approval` y `fix_auto`. Vacío ya
  no significa «el del YAML»: siempre hay un valor.
- Con D3, `choose_document` pasa a devolver siempre lo publicado (salvo motor y modelos, D4)
  y `pinned_snapshot` siempre guarda la revisión publicada.
- Los diales documento viajan en `values`, `initial` y `factory` como objetos; `factory` es el contenido del fichero sembrado.
- La ficha de una review enseña una línea por tramo cuando la revisión de diales
  cambió entre tramos.

## Riesgos

- **Seguridad de la autonomía.** Sin techo en el fichero, cualquiera que pueda
  publicar en `/config` puede pasar a `fix_auto`. Hoy la interfaz exige sesión con
  rol (`PANEL_SESSION_ROLE`). Mitigación: el cambio de `max_autonomy` queda en
  `panel_config_history` con su actor, como cualquier dial. Se acepta sin más tope
  (pregunta 3).
- **El perfil del repo ejecuta órdenes.** Sus `setup` y `checks` corren en el
  sandbox. Publicarlos desde la interfaz da a quien publica la misma capacidad que
  hoy tiene quien edita el fichero. Sigue corriendo con `--network none` y el
  aislamiento de siempre. Se acepta.
- **Interruptores en caliente.** Apagar `SANDBOX_ENABLED` con un fix en vuelo: el fix
  en curso termina y el siguiente no se toma.
- **Reviews que cambian a mitad.** Con D3, un reintento puede correr con otro
  presupuesto u otros modelos que el primer intento. Eso es lo que se pide. La ficha
  lo deja a la vista.

## Criterios de hecho

- Poner `PANEL_CONFIG_LOCK=llm_max_findings` en el entorno no impide publicar ese
  dial y deja un aviso en el log.
- Publicar `max_autonomy=fix_auto` con `autonomy.yaml` sin `max_autonomy` hace que
  el motor de política use `fix_auto`.
- Tras desplegar, el `max_autonomy` efectivo es el de antes (`report` en desarrollo).
- Un job aparcado que vuelve a la cola después de publicar `llm_max_findings=5` corre
  con `5`. Su ficha dice qué revisión usó cada tramo.
- Un job con hilo `llm` y lo publicado en `claude`, o con otro modelo de persona,
  termina con los suyos y la ficha lo avisa.
- Con la base de datos sembrada, borrar `config/autonomy.yaml`, `config/models.yaml`
  y el perfil no cambia ninguna review. Publicar un YAML inválido responde `400`.
- Publicar `teams_enabled=true` sin los secretos de Teams responde `400`; con ellos,
  la siguiente review avisa por Teams sin reiniciar nada.
- `make ci` y `make docs-check` en verde. Documentos al día: ADR nuevo, `CONTEXT.md`
  (**Dial**, **Foto de diales**, **Techo de autonomía**), `docs/operacion.md` §2 y
  `docs/arquitectura.md`.

## Enmiendas de la implementación (2026-12-05)

Lo que B2–B4 decidieron y la spec no decía. Lo recoge
[ADR-0046](../../../adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md).

- **La vía `LLM_*` se retira.** `LLM_MODEL` y `LLM_BASE_URL` se ignoran con un aviso,
  como `MODELS_CONFIG`: el registro sale siempre del dial `models_registry`, sin
  registro implícito. D8 solo hablaba de las claves.
- **El perfil y los intentos de la wave viajan en el job.** El `fix-worker` y el
  `sandbox-runner` no leen Postgres. El worker sella en cada wave el perfil publicado
  (`FixJob.profile`) y `max_fix_attempts_job` (`FixJob.max_attempts`). El `fix-worker`
  reenvía el perfil en `POST /verify`, y el worker manda el `context_denylist` en
  `POST /workspaces`. Un job sin perfil (anterior a 040) se verifica con el de
  fábrica y lo avisa.
- **El registro se monta sin mirar el interruptor del LLM.** Un único
  `RegistryProvider` por proceso lo rehace cuando cambia el documento publicado.
  `llm_reviewer_enabled` solo decide si una review **nueva** monta modelos: un hilo
  que ya los fijó los conserva aunque se apague el interruptor (D4).
- **Una referencia `${VAR}` se valida por su nombre, no por su valor.** El `web`, que
  publica, no ve los secretos del worker. Publicar responde `400` si `api_key` es un
  literal o nombra algo que no es un campo `Secret` de origen «tercero». Que la
  variable tenga valor lo comprueban el arranque del worker y su anuncio de
  integraciones.
- **Presencia de una integración = algún secreto declarado.** D9 decía «si sus
  secretos están». La implementación exige todos si el entorno declara alguno de los
  de terceros (fail-closed a medias), y ninguno si no declara ninguno. Un valor de
  ejemplo cuenta como declarado, para que el arranque lo rechace en producción. El
  worker anuncia lo que falta (`integrations` en `reviews:worker:engines`) y el panel
  responde `400` si se enciende una integración incompleta o sin anuncio.
- **El escritorio enseña los diales documento en solo lectura hasta B5** (y la
  pantalla `/config` de la SPA, también). Se publican por `POST /config` (YAML u
  objeto); el editor `YamlField` es IM16.

## Enmiendas

- **2026-12-07, IM15 no fusiona secciones.** El escritorio reparte a propósito los
  diales de Operación en secciones temáticas (Parches, Vida de una revisión,
  Reintentos, Teams, Sandbox y Motor), mientras la SPA los agrupa en una
  «Operación» plana. Se deja el reparto fino: fusionarlas escondería cada dial en
  una lista larga y rompería la navegación por tarea que ya tienen los operadores.
  Lo que IM15 pedía de verdad —sin estado bloqueado y con `max_autonomy` en un
  selector— se cumple. La sección «Operación» existe en la SPA.
- **2026-12-07, IM16 es un editor validado en el servidor.** `YamlField` publica el
  texto tal cual. La validación sigue siendo la de `panel_config._coerce_document`,
  que responde `400` con `field` y la línea («YAML inválido (línea 7): …»). El
  escritorio lee esa línea del mensaje y la enseña bajo el campo; no duplica el
  parser.
- **2026-12-07, IM17 usa el aviso que ya calculaba el servidor.** `pinned_drift`
  existía en `ReviewDetail` desde B1 y ninguna vista lo pintaba. La ficha de la SPA
  lo enseña en una alerta. El escritorio no tiene ficha de review y no cambia.

## Preguntas abiertas

Ninguna. Respuestas del 2026-12-05:

1. Pasan a la interfaz todos los candidatos (D5, D7–D10).
2. Motor y modelos se quedan fijos en una review ya empezada (D4).
3. El techo de autonomía se quita del todo, sin tope en el código (D2).
