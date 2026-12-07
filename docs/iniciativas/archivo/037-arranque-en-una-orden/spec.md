Última modificación: 2026-12-07 | Creado: 2026-12-03

# Arranque en una orden, con credenciales comprobadas y estado que sobrevive

> **Estado:** implementada
>
> **Implementada:** 2026-12-07. `make up` es `scripts/up.py`
> ([ADR-0041](../../../adr/0041-el-sistema-arranca-entero.md)); el arranque del
> perfil `stack` lo sustituyó después la 050. AR22 se comprobó en una máquina
> limpia con la llave de age.
>
> **Entrega objetivo:** quien no conoce el proyecto lo arranca con `make up`. Esa
> orden comprueba las credenciales, pide las que no funcionan y levanta todo, con
> los dos motores, sea cual sea el que se use. Lo que se configura desde el panel y
> lo que vive en Redis aguanta reconstruir y parar los contenedores.

---

## 1. Objetivo

Problemas observados el 2026-12-02 y el 2026-12-03:

1. **Demasiadas órdenes.** El `Makefile` tiene 39 objetivos. Solo para arrancar hay
   siete (`bootstrap`, `env`, `apparmor`, `up`, `panel`, `claude`, `panel-claude`), y
   hay que saber qué perfil de Compose (`panel`, `claude`) corresponde a lo que se
   quiere hacer. Con [036](../../036-motor-elegido-desde-el-panel/spec.md), el motor se
   elige en el panel y el runner de Claude tiene que estar siempre levantado: el
   perfil `claude` deja de tener sentido.
2. **Nadie comprueba las credenciales antes de arrancar.** `make status`
   (`scripts/status.py`) prueba cada una contra su servicio, pero hay que conocerla y
   ejecutarla aparte. Una clave caducada se descubre cuando falla la primera review.
3. **El token de Claude Code caduca a las 12 h aunque siga siendo válido.** El panel
   lo guarda con `CLAUDE_SESSION_TTL_S=43200`, y `session_active` borra el fichero en
   la primera lectura posterior. El 2026-12-03 los dos lanzamientos de la mañana se
   aparcaron con motivo `session` por esto, no porque Anthropic rechazara el token.
4. **El estado se pierde.**
   - Redis no tiene volumen con nombre (usa el anónimo de la imagen) ni AOF. Tras
     `make down` y `make up` se pierden el historial, las pausas, las DLQ, los jobs
     aparcados, el canal y los hilos de Teams y los metadatos de las reviews.
   - El 2026-12-02 a las 16:34 se recrearon `pg_data` y `claude_session`: se perdieron
     los diales publicados (`panel_config` vacía) y el destino de Claude
     (`backend.json`). En el repo no hay nada que borre volúmenes, así que fue a mano.
     Hipótesis: la 035 versionó `POSTGRES_PASSWORD`, Postgres solo la aplica al crear
     el volumen, y borrar el volumen es el atajo obvio cuando la contraseña ya no
     coincide.

## 2. No-objetivos

- **El compose de producción y el entorno `prod`.** Siguen fuera, como en
  [035](../035-secretos-versionados/spec.md).
- **Copias de seguridad.** Que el estado sobreviva a reconstruir y parar los
  contenedores no es un backup del host.
- **Rotación automática de credenciales de terceros.** Se detecta la que no funciona
  y se pide; no se renueva sola.
- **Elegir el motor.** Es [036](../../036-motor-elegido-desde-el-panel/spec.md).

## 3. Decisiones

| # | Decisión | Por qué |
|---|---|---|
| D1 | `make up` es la única orden de arranque. Hace, en orden: dependencias, entorno descifrado, credenciales, AppArmor, Postgres, `docker compose up --build -d`, espera a que todo esté sano y enseña la URL del panel y el estado de cada motor. | Una persona nueva no tiene que saber qué hay debajo. Cada paso ya existe por separado (`bootstrap-env.sh`, `env.py`, `status.py`, `apparmor-claude-runner.sh`); falta encadenarlos. |
| D2 | Desaparecen los perfiles `panel` y `claude` de `docker-compose.yml`. `docker compose up` levanta todo. | Con el motor elegido en el panel (036), el runner y el panel son parte del sistema, no extras. Un perfil olvidado deja un motor sin servicio. Sustituye la parte opt-in de [ADR-0020](../../../adr/0020-panel-como-servicio-aparte.md), [ADR-0028](../../../adr/0028-cli-claude-fuera-del-worker.md) y [ADR-0037](../../../adr/0037-la-skill-con-un-backend-ajeno.md) (ADR nuevo). |
| D3 | Cada `Secret` declara su origen: `tercero` (lo emite otro sistema: VCS, LLM, Teams, clúster, registro) o `interno` (lo comparten nuestros servicios: bearers, webhook, sesión del panel, contraseña de Postgres). | La lista de qué se prueba y qué se genera tiene que salir de la declaración ([ADR-0022](../../../adr/0022-contrato-de-secretos-declarado.md)), no de una segunda lista en un script. |
| D4 | Un secreto `tercero` que falta o falla su prueba se pide en la terminal, sin eco. Se prueba el valor nuevo y, si funciona, se guarda cifrado en `secrets/dev.env` con `env.py set_values`. `make up` recuerda que hay que commitearlo. El operador puede saltarlo: el módulo o el motor que lo necesita queda «no disponible». | Decidido el 2026-12-03: el fichero versionado y cifrado es la fuente del entorno ([ADR-0039](../../../adr/0039-secretos-versionados-con-sops.md)). Un fichero local aparte sería otro sitio que puede mentir. |
| D5 | Un secreto `interno` que falta se genera (`secrets.token_urlsafe`) y se guarda igual. No se pide. | Nadie tiene que inventarse un bearer. |
| D6 | Sin terminal interactiva (CI, `make up < /dev/null`), `make up` no pregunta: lista lo que falta o falla y sale con código distinto de 0. | Una orden que se queda esperando en un CI es peor que una que falla. |
| D7 | La sesión de Claude Code no caduca a ciegas. `CLAUDE_SESSION_TTL_S` pasa a `0` por defecto (sin caducidad local; un valor positivo sigue siendo un techo). Un token vale si una llamada real con él funciona (§4.3), no según cómo formatee el error el CLI (Q1). Si una ejecución del CLI falla sin un motivo ya clasificado (`quota`, `ceiling`, `gateway`…), el runner repite esa comprobación; si el token no pasa, borra el fichero y el job se aparca como `session`, que ya pide el token en el panel y en Teams. | El token de `claude setup-token` dura mucho más de 12 h. Pedirlo cada día no protege nada: el token sigue siendo válido en el fichero hasta que se borra. |
| D8 | Cada `make up` comprueba, con el destino Anthropic, el token que haya guardado, con una llamada real. Si no hay o no funciona, lo pide en la terminal, prueba el nuevo y lo escribe en el volumen `claude_session` desde el contenedor del runner. | Así el arranque deja los dos motores listos sin abrir el navegador. El panel sigue siendo el camino para renovarla con el sistema en marcha. |
| D9 | Redis pasa a un volumen con nombre (`redis_data`) con `appendonly yes`. La primera vez, `make up` copia el `dump.rdb` del volumen anónimo actual. | Pausas, DLQ, historial y el canal de Teams son estado, no caché. |
| D10 | Si Postgres rechaza la contraseña de `secrets/dev.env` sobre un `pg_data` existente, `make up` la alinea con `ALTER ROLE` por el socket local del contenedor (el `pg_hba` de la imagen confía en él). | Es la rotación que ya documenta `docs/operacion.md` §3, hecha sola. Quita el motivo para borrar el volumen. |
| D11 | `make down` nunca borra volúmenes. `make reset` borra el estado de las reviews y **conserva la configuración** (Q2, §4.5), tras pedir que se escriba el nombre del proyecto. No hay reset total en el `Makefile`: `docs/operacion.md` explica `docker compose down -v` y lo que se pierde. | Borrar tiene que ser una decisión explícita, no un `-v` de costumbre. El reset que hace falta en el día a día es «empezar las reviews de cero», no «perder el token y los diales». |
| D12 | El `Makefile` se agrupa: `make help` enseña solo `up`, `down`, `status`, `logs`, `test` y `ci`; `make help-all`, el resto. Se quitan `panel`, `claude`, `panel-claude` y `bootstrap` (pasan a ser pasos de `up`). Las siete variantes de `eval` pasan a `make eval` con variables (`RECORD=1`, `LIVE=1`, `TOOLS=1`, `VERIFIER=1`). `env-*`, `apparmor`, `twg-credentials`, `frontend-*`, `panel-dev` y `smoke` se quedan, solo en `help-all`. | El CI y la documentación usan `ci`, `test`, `docs-check`, `frontend-check` y `apparmor`: esos nombres no cambian. |

## 4. Diseño o contrato

### 4.1 Lo que hace `make up`

```mermaid
flowchart TD
    A[dependencias: docker, uv, sops, age, llave] --> B[descifrar secrets/dev.env]
    B --> C{secretos internos que faltan}
    C -->|generar y guardar| D
    C -->|ninguno| D{secretos de terceros}
    D -->|probar cada uno| E{¿funciona?}
    E -->|no, con TTY| F[pedir, probar, guardar cifrado]
    E -->|no, sin TTY| X[listar y salir con error]
    E -->|sí| G
    F --> G[materializar .env]
    G --> H[AppArmor si el host lo tiene]
    H --> I[Postgres: alinear contraseña si hace falta]
    I --> J[docker compose up --build -d]
    J --> K[esperar healthchecks]
    K --> L{sesión de Claude con destino Anthropic}
    L -->|falta o no vale, con TTY| M[pedir y escribir en el volumen]
    L -->|vale| N
    M --> N[URL del panel, estado de cada motor y aviso de commit si cambió dev.env]
```

- Lo orquesta `scripts/up.py`. Reutiliza `env.py` (descifrar, `set_values`,
  materializar) y las pruebas de `status.py`. `make up` solo lo invoca.
- Las pruebas de terceros que no necesitan el stack en marcha (VCS, LLM, clúster,
  registro, Teams) se hacen antes del `compose up`. Las de secretos internos siguen
  en `make status`, que necesita el stack en marcha.
- Qué se prueba depende de los módulos activos (`settings._FEATURES`) y no del motor:
  los dos motores están siempre disponibles para elegir.

### 4.2 Credenciales de terceros

| Credencial | Prueba | Si se salta |
|---|---|---|
| `GITHUB_TOKEN` o `TWG_BBC_TOKEN` (según `VCS_PROVIDER`) | Lectura del repo (ya en `status.py`) | No arranca: sin VCS no hay review |
| Claves del registro de modelos (`config/models.yaml`, `${VAR}`) o `LLM_API_KEY` | `GET /models` de cada proveedor (ya en `status.py`) | El motor `llm` queda no disponible |
| `NAN_API_KEY` | `GET /v1/models` del clúster (**nueva**: hoy `status.py` no la prueba) | El destino «clúster» del motor `claude` queda no disponible |
| Credenciales de Teams (si `TEAMS_ENABLED`) | Token del bot (ya en `status.py`) | El canal de Teams queda apagado |
| `SANDBOX_REGISTRY_TOKEN`, `SANDBOX_GIT_TOKEN`, `CLAUDE_GIT_TOKEN` (si tienen valor) | Lectura del registro o `git ls-remote` (ya en `status.py`) | Se vacían y se usa lo que ya hay por defecto |
| Sesión de Claude Code (volumen, no `dev.env`) | Ver §4.3 | El destino Anthropic queda no disponible; el panel la pide |

Un valor nuevo **nunca** se imprime ni se escribe en `.env` sin pasar por
`secrets/dev.env`.

### 4.3 Sesión de Claude Code

- `claude-runner` gana `POST /session/check`: lanza el CLI con el token del fichero,
  un turno y un prompt trivial, y responde `{valid, detail}` (enmienda
  2026-12-03: `detail`, porque `reason` ya es el motivo clasificado de
  `GET /session`). Abre con el bearer del runner o con `CLAUDE_CHECK_TOKEN`, que
  solo abre esta ruta y es el que tiene el panel. Lo usan `make up` y el
  panel al guardar un token. No se llama en cada review.
- «Funciona» es que esa llamada termine con un `result` sin error. Cualquier otro
  desenlace es «no funciona», con el texto del error como pista para el operador.
  Así no hace falta reconocer el formato del rechazo de autenticación (Q1).
- Durante la operación, una ejecución que falla sin motivo clasificado dispara la
  misma comprobación (D7). Hoy ese caso no tiene tratamiento propio.
- `make up` escribe el token con `docker compose exec -T claude-runner python -m
  agent_review.claude_session write`, que lo lee por stdin. No pasa por la línea de
  comandos ni por el entorno.

### 4.4 Persistencia

| Qué | Dónde | Hoy | Con 037 |
|---|---|---|---|
| Diales publicados, checkpoints | Postgres, `pg_data` | Volumen con nombre | Igual; contraseña alineada (D10) |
| Sesión y destino de Claude | `claude_session` | Volumen con nombre | Igual |
| Colas, pausas, DLQ, historial, Teams, metadatos | Redis | Volumen anónimo, solo RDB | `redis_data` con AOF (D9) |

### 4.5 Qué borra `make reset`

Para antes los servicios de la aplicación (todos salvo `postgres` y `redis`), borra y
vuelve a levantar.

| Se borra | Se conserva |
|---|---|
| Postgres: `checkpoints`, `checkpoint_blobs`, `checkpoint_writes` | Postgres: `panel_config`, `panel_config_history`, `checkpoint_migrations` |
| Redis: todas las claves salvo las de la derecha (colas, pausas, DLQ, aparcados, historial, metadatos, avisos, presupuesto, tarjetas de Teams) | Redis: `reviews:teams:channel` y `reviews:teams:threads` |
| Volúmenes `claude_artifacts` y `claude_checkout` (su contenido) | Volúmenes `claude_session` (token y destino) y `gateway_token` |

La lista de lo que se conserva vive en `scripts/up.py`, junto al reset, y tiene test:
una clave o tabla nueva se borra salvo que se añada ahí.

## 5. Riesgos

| Riesgo | Mitigación |
|---|---|
| Un token pegado en la terminal acaba en el historial del shell | Se lee con `getpass`, nunca como argumento. |
| `secrets/dev.env` cambia en cada máquina que renueva un token | Es lo decidido (D4). `make up` avisa del diff que hay que commitear; dos renovaciones a la vez son un conflicto de SOPS normal. |
| La prueba de la sesión de Claude gasta cupo | Un turno con un prompt trivial, solo al arrancar y al guardar. |
| Sin perfiles, un portátil levanta servicios que no usa (gateway, runner) | Es el precio de poder cambiar de motor desde el panel. Se mide el consumo en reposo en el cierre. |
| `docker compose up` a secas en un host con AppArmor y sin el perfil cargado | `claude-runner` no arranca y Compose lo dice. `make up` lo instala antes; `docs/operacion.md` lo explica. |
| Copiar el volumen anónimo de Redis falla | Se avisa y se sigue con Redis vacío: es lo que pasaría hoy tras un `make down`. |

## 6. Criterios de hecho

- En una máquina con la llave de age y sin `.env`, `make up` deja el sistema en marcha
  con los dos motores, y el panel accesible.
- Con un `GITHUB_TOKEN` revocado, `make up` lo detecta, pide uno nuevo, lo prueba, lo
  guarda cifrado y avisa de que `secrets/dev.env` tiene cambios. Con stdin cerrado,
  sale con error y lo lista.
- Un secreto interno borrado de `dev.env` se regenera sin preguntar.
- Un token de Claude válido sigue activo pasadas 12 h. Uno revocado aparca el job como
  `session` y desaparece del volumen.
- Publicar un dial, ejecutar `make down` y `make up --build` conserva el dial; las
  pausas, el historial y el canal de Teams siguen ahí.
- Con `POSTGRES_PASSWORD` cambiada en `dev.env` y el volumen viejo, `make up` arranca
  sin borrar nada.
- Tras `make reset`, el panel no tiene reviews y conserva los diales publicados, la
  sesión y el destino de Claude y el canal de Teams.
- `make help` enseña seis órdenes; `make help-all`, el resto. `make ci` en verde.
- Documentación: `README.md` (arranque en una orden), `docs/operacion.md` §1–3 y §5,
  `docs/desarrollo.md` §1, `docs/arquitectura.md` §5 (Redis persistente), ADR nuevo
  (sin perfiles) con 0020, 0028 y 0037 marcados, y [ADR-0022](../../../adr/0022-contrato-de-secretos-declarado.md)
  corregido con el origen del secreto.

### 4.6 Enmiendas tras la revisión (2026-12-03)

- **D7, §4.3.** «Funciona» sigue siendo un `result` sin error, y `make up` y el panel
  no cambian. Lo que cambia es cuándo se borra la sesión tras una caída: solo con un
  «no» **concluyente** y si el fichero sigue guardando el token que se probó. Un
  tiempo agotado, sin binario, sin evento `result`, un `api_error_status` 429 o 5xx,
  o el texto del cupo no hablan del token: la sesión se queda y la caída es un
  `502`. No se reconoce el formato del rechazo de autenticación (Q1 sigue en pie):
  se reconoce lo que no es un rechazo. Antes, una API caída al comprobar borraba un
  token bueno, que es justo lo que D7 quería evitar.
- **D9.** La migración está hecha cuando `redis_data` tiene la marca
  `.migrado-037`, no cuando el volumen existe. Si falla a medias, se borra
  `redis_data`. `make reset` y el smoke migran antes de levantar Redis.
- **D10.** La prueba de la contraseña va contra `postgres` (la IP de la red de
  compose), no contra `127.0.0.1`: el `pg_hba` de la imagen tiene
  `127.0.0.1/32 trust`, y con esa prueba el `ALTER ROLE` no se ejecutaba nunca. La
  espera de arranque va por TCP, porque en el primer arranque el servidor de
  inicialización solo escucha en el socket.
- **§4.2.** Un fallo de red de `git` o `twg`, un 408, un 429 o un 5xx dejan la
  credencial «sin probar» (aviso): no se pide ni se vacía al saltarla.
- **§4.5.** Las listas de lo que conserva el reset salen de `config_store.TABLES` y
  de `CHANNEL_KEY`/`THREADS_KEY` de `teams_bot.threads`, no de una copia.

## 7. Preguntas abiertas

Ninguna. Resueltas el 2026-12-03: iniciativa aparte de 036; los tokens renovados se guardan en
`secrets/dev.env` (D4); se quitan los perfiles (D2).

- **Q1. ¿Cómo se sabe que el token ya no vale?** Resuelta el 2026-12-03: con una
  llamada real al levantar los contenedores; si no funciona, se pide (D7, D8, §4.3).
- **Q2. ¿Qué hace `make reset`?** Resuelta el 2026-12-03: borra las reviews y conserva
  la configuración (D11, §4.5).
