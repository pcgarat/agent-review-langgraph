Última modificación: 2026-12-06 | Creado: 2026-12-04

# Los diales viven solo en la base de datos

> **Estado:** implementada
>
> **Implementada:** 2026-12-06. Vive en `Settings` (`_WithoutDials`), la migración
> `0002` y `GET /api/config` (`initial`, `factory`).

La petición del 2026-12-04 pide que la configuración que publica el
escritorio deje de salir del
`.env`. Se quita del entorno y Postgres pasa a guardarla entera. El primer valor
de cada dial es el que tiene hoy, y lo escribe una migración.

## Objetivo

Hoy un dial tiene dos fuentes. El valor inicial sale de `Settings`, es decir del
`.env` o, si falta, del default del código. `panel_config` guarda solo lo que se
aparta de ese valor ([ADR-0031](../../../adr/0031-configuracion-desde-el-panel.md)).
Si se cambia el `.env`, cambia en silencio lo que significa «Restaurar» y lo que
usa cualquier dial que nadie ha tocado.

Tras esta iniciativa:

- Los 32 diales del catálogo (`panel_config.catalog()`) se leen solo de la base
  de datos. Ningún proceso los saca del entorno.
- `panel_config` guarda el documento **completo**: todas las claves con su valor.
- Una migración versionada siembra ese documento con lo que hoy es efectivo
  (`.env` más lo ya publicado).
- Las 32 variables salen de `secrets/dev.env`, de `.env` y del bloque
  `environment` del `web` en `docker-compose.yml`.

## No-objetivos

- Los secretos, las URLs, los puertos, los binarios y lo que el proceso solo lee
  al arrancar se quedan en el entorno ([ADR-0013](../../../adr/0013-secretos-por-entorno-fail-closed.md), 038 D6).
  Convertir alguno en dial sigue siendo E7 de 038, de uno en uno.
- `config/autonomy.yaml`, `config/models.yaml` y el perfil del repo siguen siendo
  ficheros de despliegue.
- No cambia la foto por review (`dial_snapshot`) ni cuándo una review lee lo
  publicado.
- No se adopta un ORM ni Alembic. Basta un mecanismo mínimo de migraciones
  numeradas (D2).
- El panel antiguo (`frontend/`) no se toca: va a desaparecer. Sigue leyendo la
  misma API, que solo añade campos.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | Un dial **no** se carga del entorno. `Settings` sigue declarando el campo (tipo, `Dial`, default del código), pero una fuente propia de `pydantic-settings` quita las claves `Dial` del entorno y del `.env`. Si una variable de dial sigue en el entorno, el arranque avisa una vez en el log y la ignora. | Mantener el campo conserva el tipo, la ayuda y `apply_document` sin tocar a los consumidores. Ignorarla con aviso, en vez de abortar, no rompe un `.env` viejo de otra máquina. |
| D2 | Migraciones SQL numeradas en `src/agent_review/migrations/NNNN_slug.sql` (o `.py` cuando necesite lógica) y una tabla `schema_migrations(version, applied_at)`. Las aplica `ensure_schema()` dentro de un `pg_advisory_lock`, en orden y una sola vez. El `CREATE TABLE IF NOT EXISTS` de hoy pasa a ser la migración `0001`. | Hoy el esquema se crea con `IF NOT EXISTS` y no hay forma de sembrar datos una sola vez. Un cerrojo evita que `web` y `worker` migren a la vez. |
| D3 | La migración `0002_diales_iniciales` escribe una revisión nueva con el documento **completo**. Para cada dial: el valor ya publicado en `panel_config.overrides` si existe; si no, el que el `.env` tiene hoy; si no, el default del código. Los valores del `.env` de hoy quedan **escritos en la migración**, no se leen al ejecutarla. Actor `migracion-0002`, con su fila en `panel_config_history`. | Es lo que hoy usa de verdad una review, así que nada cambia al desplegar. Leer el entorno al migrar no funcionaría, porque las variables ya no estarán ahí. |
| D4 | El valor inicial de un control pasa a ser **lo publicado**. `initial_values` deja de leer `Settings` y lee el documento vigente. El diff de `document_for` desaparece: publicar guarda el formulario entero. | Con una sola fuente, «solo lo que se aparta» ya no tiene contra qué compararse. |
| D5 | «Restaurar» devuelve el control al valor **publicado** (deshace el borrador de ese campo). Un nuevo «Valor de fábrica» pone el default del código en el formulario, sin escribir. | Es lo que el operador espera al ver el formulario. El default del código sigue a mano, pero solo si se pide. |
| D6 | Un dial que el código añade y no está en el documento toma el default del código hasta que alguien publique. Uno que el código retira se ignora al leer y desaparece en la siguiente publicación. | Un despliegue nuevo no debe exigir una migración por cada dial nuevo. |
| D7 | `PANEL_CONFIG_LOCK` se queda en el entorno. Bloquear un dial ahora significa que el panel no lo puede cambiar; su valor es el publicado. | El candado es una decisión de despliegue, no un dial. |
| D8 | Sin Postgres, en desarrollo, el almacén en memoria arranca con los defaults del código. En producción no cambia: no arranca. | Sin base de datos no hay de dónde sacar los valores sembrados. |
| D10 | El destino del CLI es solo el dial `claude_model`. `CLAUDE_UPSTREAM` se retira y deja de dar el valor inicial. El default del código pasa de vacío a `claude`, y un valor vacío se lee como `claude`. `CLAUDE_GATEWAY_MODEL` se queda en el entorno solo como el modelo con el que el worker sondea el gateway. | Respuesta a la pregunta 3: el destino tiene que poder cambiarse desde el escritorio, y `claude_model` ya lo expresa entero. Un segundo dial para lo mismo podría contradecirlo. |
| D9 | Un ADR nuevo sustituye a ADR-0031 en «el valor inicial es el que `Settings` ya resolvió» y en «el documento solo contiene las claves que se apartan». El resto de ADR-0031 sigue vigente. | Un ADR aceptado no se reescribe. |

## Diseño

```mermaid
flowchart LR
  M[migraciones 0001, 0002] -->|siembra| PC[(panel_config<br/>documento completo)]
  P[panel / escritorio] -->|POST /config<br/>formulario entero| PC
  PC -->|GET /api/config<br/>initial = publicado| P
  PC -->|foto al empezar| W[worker]
  E[.env] -.->|ya no lleva diales| W
```

### Contrato de `/api/config`

- `initial` es el documento publicado, completado con los defaults del código para
  los diales que falten (D6).
- Se añade `factory` con los defaults del código, para «Valor de fábrica».
- `POST /config` sigue con compare-and-swap y `409`. Guarda todas las claves del
  catálogo; las bloqueadas conservan su valor publicado.
- `painted` se compara con lo publicado ahora: si difiere, o el despliegue añadió o
  retiró un dial, el guardado responde `409`.

### Valores que siembra `0002`

Diales cuyo valor del `.env` de hoy difiere del default del código:

| Dial | `.env` hoy | Default del código |
|---|---|---|
| `review_engine` | `claude` | `llm` |
| `review_tools_roles` | `correctness` | *(vacío)* |

Los otros 30 coinciden con el default del código. Si `panel_config` ya tiene
algo publicado, gana eso (D3).

### Lo que se retira

- Las 32 variables de `secrets/dev.env` (y, por tanto, de `.env` al materializarlo),
  más `CLAUDE_UPSTREAM` (D10).
- Su interpolación en `docker-compose.yml` (servicio `web`) y la exigencia de
  `tests/test_compose.py` de que estén todas.
- `apply_document` mezcla el documento completo y ya no depende de lo que haya en
  el entorno.

### Enmiendas de la implementación (2026-12-04)

- Un dial bloqueado se aplica: vale lo publicado (D7). Antes `apply_document` lo
  descartaba porque su valor era el del entorno.
- `make eval TOOLS=1` pasa `--tools` en vez de `REVIEW_TOOLS_ROLES=correctness`, que
  ya no tendría efecto. `make status` comprueba `claude-runner` sea cual sea el motor,
  y `make up` ya no lee el motor del `.env`.
- La ficha de una review sin motor en su rastro toma el motor publicado, no el del
  entorno del `web`.
- `claude-runner` deja de recibir `REVIEW_ENGINE`, `CLAUDE_MAX_TURNS`,
  `CLAUDE_TIMEOUT_S`, `CLAUDE_MODEL` y `CLAUDE_UPSTREAM`: el worker manda modelo y
  techos en cada `POST /run`.
- `make env-check` y `tests/test_compose.py` rechazan un dial en un fichero de
  entorno o en el `environment` de un servicio.

## Riesgos

- **Un despliegue con otro `.env`** (producción u otra máquina) tiene valores
  distintos de los sembrados. La migración usaría los de esta máquina. Mitigación:
  ver la pregunta abierta 1.
- **Romper el orden de arranque.** Si `worker` lee antes de que `web` migre, ve un
  documento sin sembrar. Mitigación: los dos llaman a `ensure_schema()` y el
  cerrojo de D2 los serializa.
- **Hilos viejos.** Un checkpoint con `dial_snapshot.overrides` parcial se montaba
  sobre `Settings`. Ahora se monta sobre los defaults del código más esos
  overrides. Si el `.env` decía otra cosa, un reintento sin `repin` cambiaría de
  valores. Se cubre con un test.
- **Variables olvidadas en un `.env` local.** D1 las ignora y avisa en el log.

## Criterios de hecho

- `grep` de cualquiera de los 32 nombres en `secrets/dev.env`,
  `docker-compose.yml` y `.env` materializado: cero resultados.
- Con una base de datos vacía, `make up` deja `panel_config` en revisión 1 con
  las 32 claves, y el escritorio pinta `review_engine = claude`.
- Con un `panel_config` que ya tenía overrides, la migración conserva esos valores.
- La migración no se aplica dos veces, aunque `web` y `worker` arranquen a la vez.
- Poner `LLM_MAX_FINDINGS=99` en el entorno no cambia lo que usa la review y deja
  un aviso en el log.
- `make ci` en verde. Docs al día: ADR nuevo, ADR-0031 corregido,
  `CONTEXT.md` (**Dial**, **Motor**, **Destino del CLI**), `docs/operacion.md` §2
  y `docs/arquitectura.md`.

## Preguntas abiertas

Ninguna. Respuestas del 2026-12-04:

1. La migración lleva escritos los valores de este `.env` (D3).
2. Sí al botón «Valor de fábrica» (D5).
3. El destino del CLI es un dial: `claude_model`, y `CLAUDE_UPSTREAM` se retira (D10).
4. El panel antiguo no se toca (no-objetivos).
