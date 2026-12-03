Última modificación: 2026-12-03 | Creado: 2026-12-03

# Plan: arranque en una orden, con credenciales comprobadas y estado que sobrevive

## Overview

Siete bloques. Los cuatro primeros son independientes entre sí y cada uno deja `make
ci` en verde: el origen de cada secreto (A), la persistencia y el reset (B), Compose
sin perfiles (C) y la sesión de Claude sin caducidad ciega (E). D, el orquestador de
credenciales, necesita A. F encadena todo en `make up` y reorganiza el `Makefile`. G
cierra la documentación. Spec: [spec.md](spec.md).

## Decisiones de implementación

- **Origen del secreto (D3).** `Secret` gana `origin: Literal["tercero", "interno"]`,
  obligatorio: `__post_init__` falla si falta, así que no se puede declarar un
  secreto nuevo sin decidirlo. Las claves de `SECRETOS_EXTRA` de `scripts/env.py`
  pasan a llevar su origen (`POSTGRES_PASSWORD` interno, `NAN_API_KEY` tercero). Las
  `${VAR}` de `config/models.yaml` son de tercero por definición.
- **Pruebas de terceros.** `scripts/status.py` se parte: las pruebas que no necesitan
  el stack (VCS, LLM, Teams, registro, `git ls-remote`) pasan a
  `scripts/credenciales.py`, que usan `status.py` y `up.py`. Se añade la de
  `NAN_API_KEY` (`GET /v1/models` del clúster). Cada prueba se registra por nombre de
  variable: el orquestador sabe qué probar a partir del origen, no de una lista.
- **Orquestador (D1, D4–D6).** `scripts/up.py`, con subcomandos `up` y `reset`. Usa
  `env.py` como librería (descifrar, `set_values`, `materialize`). Los secretos se
  piden con `getpass` y se prueban antes de guardarlos. `sys.stdin.isatty()` decide
  entre preguntar y fallar. Saltar una credencial la deja como estaba y se apunta en
  el resumen final.
- **`NAN_API_KEY`.** Hoy `SECRETOS_EXTRA` dice que no se versiona porque su valor es
  la clave quemada de P7 ([015](../015-puesta-en-marcha-real/spec.md)). Una clave
  nueva sí se guarda cifrada (D4); el motivo de la excepción se reescribe y P7 queda
  resuelto en cuanto alguien renueve la clave con `make up`.
- **Postgres (D10).** Antes del `compose up` de la aplicación, `up.py` levanta solo
  `postgres` y prueba la contraseña por TCP. Si se rechaza sobre un `pg_data` que ya
  existe, ejecuta `ALTER ROLE reviews PASSWORD …` con `docker compose exec -T
  postgres psql` por el socket local, pasando el valor por stdin.
- **Redis (D9).** `command: ["redis-server", "--appendonly", "yes"]` y volumen
  `redis_data:/data`. La primera vez (volumen recién creado y vacío), `up.py` busca el
  volumen anónimo del contenedor anterior con `docker inspect` y copia su `dump.rdb`
  con un contenedor efímero antes de arrancar Redis. **Enmienda 2026-12-03:** Redis
  7 arrancado con `appendonly yes` sobre un volumen que solo tiene `dump.rdb` crea
  un AOF vacío e ignora el RDB (comprobado con un volumen temporal). La copia se
  carga primero en un Redis efímero **sin** AOF, se activa con `CONFIG SET
  appendonly yes` (que escribe el AOF desde lo cargado) y se apaga. El orden es
  `SAVE` en el Redis viejo, `stop`, copia, carga, AOF y apagado.
- **Reset (D11, §4.5).** `up.py reset` pide el nombre del proyecto, para los
  servicios de la aplicación, hace `TRUNCATE` de las tres tablas de checkpoints,
  borra en Redis todas las claves salvo `CONSERVAR_REDIS`, vacía `claude_artifacts` y
  `claude_checkout` con un contenedor efímero y vuelve a levantar. `CONSERVAR_REDIS`
  y `CONSERVAR_POSTGRES` son constantes con test.
- **Sin perfiles (D2).** Se quitan `profiles:` de `web`, `claude-runner`,
  `nan-gateway`, `nan-gateway-token` y `nan-gateway-egress`. `tests/test_compose.py`
  pasa a afirmar que ningún servicio tiene perfil. El `environment` del `web` deja
  de necesitar `REVIEW_ENGINE` como pista de perfil.
- **Sesión de Claude (D7, D8).** `claude_session_ttl_s` pasa a `0.0` (sin caducidad)
  y `write_session` acepta `0`. `claude-runner` gana `POST /session/check` (bearer
  del runner): ejecuta el CLI con el token, `--max-turns 1` y un prompt trivial, y
  devuelve `{valid, detail}`. `python -m agent_review.claude_session write` lee el
  token por stdin y lo escribe en `CLAUDE_SESSION_PATH`; `up.py` lo invoca con
  `docker compose exec -T claude-runner`. En el runner, un `POST /run` que acaba sin
  motivo clasificado llama a la misma comprobación y, si falla, borra el fichero y
  responde `session`. El panel la llama al guardar un token y rechaza uno que no
  pase.
- **Makefile (D12).** `make help` filtra por un marcador `##!` (los seis del día a
  día). `make help-all` muestra todo. `up` invoca `scripts/up.py up`. `eval` acepta
  `RECORD=1`, `LIVE=1`, `TOOLS=1` y `VERIFIER=1`; las combinaciones de hoy se
  conservan como recetas internas. Se borran `panel`, `claude`, `panel-claude`,
  `bootstrap` y las seis variantes de `eval-*`; `bootstrap-env.sh` queda como primer
  paso de `up.py`.
- **ADR.** Uno nuevo, «el sistema arranca entero», que sustituye el opt-in por perfil
  de ADR-0020, la consecuencia de ADR-0028 sobre `docker compose up` sin perfil y el
  «solo con el perfil `claude`» de ADR-0037 §2. ADR-0022 recibe una corrección con el
  eje `origin`. Si 036 escribe antes el suyo, se toma el siguiente número libre.

## Orden y dependencias

```mermaid
flowchart LR
    A["A · origen del secreto"] --> D["D · credenciales"]
    B["B · persistencia y reset"] --> F["F · make up y Makefile"]
    C["C · sin perfiles"] --> F
    D --> F
    E["E · sesión de Claude"] --> F
    F --> G["G · docs y cierre"]
```

A, B, C y E se pueden hacer en cualquier orden. Se empieza por B porque es lo que hoy
pierde datos.

## Checkpoints

- **A:** declarar un `Secret` sin `origin` falla al importar `Settings`. `make
  env-check` en verde.
- **B:** con un dial publicado y una pausa en Redis, `docker compose down` y `up`
  conservan los dos. `make reset` deja el panel sin reviews y conserva el dial, la
  sesión de Claude y el canal de Teams. Con `POSTGRES_PASSWORD` cambiada, `up.py`
  alinea la contraseña sin borrar `pg_data`.
- **C:** `docker compose config` no tiene perfiles y `docker compose up -d` levanta
  `web` y `claude-runner`.
- **D:** con un `GITHUB_TOKEN` inválido y TTY simulada, `up.py` lo pide, lo prueba,
  lo guarda cifrado y avisa del diff; sin TTY sale con 1 y lo lista. Un secreto
  interno borrado se regenera.
- **E:** una sesión sin `expires_at` sigue activa. `POST /session/check` con un
  token inválido (CLI falso) responde `valid: false`. Un `POST /run` que falla sin
  motivo y con token inválido responde `session` y borra el fichero.
- **F:** `make help` enseña seis órdenes. `make up` en una máquina sin `.env` deja
  todo sano.
- **G:** `make ci` en verde y documentos vivos al día.

## Riesgos

Los de la spec §5. Además:

- **Un worker que no arranca con una clave LLM rechazada.** La spec deja «saltar»
  como «el motor queda no disponible». Si `run_worker` sondea los modelos al
  arrancar y aborta, saltar una clave LLM tumbaría el worker entero. Se comprueba en
  D; si pasa, el sondeo se convierte en aviso y el motor `llm` se anuncia como no
  disponible (enlaza con [036](../036-motor-elegido-desde-el-panel/spec.md) D4).
- **El volumen anónimo de Redis ya no existe** si el contenedor se borró con `down`.
  La copia es *best-effort*: se avisa y se sigue.
- **`make` sin TTY dentro de `make`.** `make up` invoca Python directamente, sin
  tuberías, para que `isatty()` vea la terminal de quien lo lanza.
