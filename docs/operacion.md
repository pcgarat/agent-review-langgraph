Última modificación: 2026-12-31 | Creado: 2026-10-11

# Operación

Cómo se levanta, se configura, se verifica y se diagnostica el agente. La
arquitectura está en [`arquitectura.md`](arquitectura.md) y el vocabulario, en
[`CONTEXT.md`](../CONTEXT.md).

---

## 1. Arranque

La primera vez, con el mínimo para publicar una review, está en el
[README](../README.md). Lo de aquí es el arranque de operación: la misma orden,
qué hace cada paso y el mapa de servicios.

```bash
make up                           # el escritorio y lo que necesita; el resto se arranca desde él
make status                       # contenedores, URLs y prueba de credenciales
make logs                         # logs del worker (S=<servicio> para otro)
```

`make up` ejecuta `scripts/up.py up`
([050](iniciativas/archivo/050-escritorio-arranca-el-stack/spec.md),
[ADR-0056](adr/0056-el-escritorio-arranca-el-resto.md)). Levanta el escritorio y
lo que necesita para configurarse. El resto del Compose lleva el perfil `stack`
y se arranca desde Despliegue → Arranque. Los pasos, en orden:

1. **Dependencias.** `scripts/bootstrap-env.sh` exige `docker`, el plugin de
   Compose y `uv`. Tu usuario tiene que estar en el grupo `docker`: es lo único
   que pide sudo, una vez por máquina y fuera del repo. Ninguna orden del
   `Makefile` lo pide
   ([051](iniciativas/archivo/051-arranque-sin-sudo/spec.md)). `sops`, `age` y la llave avisan si faltan: sin ellos no se
   importa `secrets/dev.env`, y el arranque sigue. Avisa si falta el perfil
   AppArmor.
2. **Entorno.** `data/` y `var/` vienen con el repo (un `.gitkeep`) para que
   Docker no las cree como root al montarlas; si faltan, las crea con tu
   usuario. Si `data/`, `var/` o `data/stack.env` son de root, o
   `data/stack.env` es una carpeta vacía, para y propone `make permisos`; si es
   una carpeta con contenido, pide revisarla y borrarla con `rm -r`. Si
   `data/stack.env` no existe, lo crea: con las claves que
   pueda descifrar de `secrets/dev.env` y, si no, con las que hubiera en el
   `.env` anterior, más los bearers internos generados. Si el fichero ya tiene
   claves, no las rota. La excepción es el que crea `web` al arrancar si
   `docker compose up` va antes que `make up`: lleva una línea de comentario
   («Valores de fábrica: lo creó web…») y, mientras la tenga, `make up` le
   importa encima lo que pueda descifrar. Guardar desde Arranque quita esa
   línea. Después fija `POSTGRES_PASSWORD` en `.env` (la que ya
   hubiera, o una nueva), en `0600`, y quita de `.env` las claves que ya están
   en `data/stack.env`. Conserva el resto con sus comentarios: Compose lee de ahí
   `COMPOSE_PROJECT_NAME` y `PANEL_PORT`, y sin el primero los volúmenes con
   nombre serían otros.
3. **AppArmor.** `scripts/apparmor-claude-runner.sh`, para que el perfil `stack`
   pueda arrancar `claude-runner` después. Sin sudo: si falta, lo carga desde
   un contenedor (más abajo).
4. **Datos de Postgres.** Si `data/postgres` no tiene `PG_VERSION` y el volumen
   antiguo `pg_data` sí, para `postgres`, comprueba que ningún contenedor en
   marcha monta el volumen y lo copia a la carpeta, sin borrarlo. Si la carpeta
   no está vacía, no copia. `PG_VERSION` se mira desde un contenedor: la carpeta
   es del uid 70 con `0700` y el usuario del host no puede entrar.
5. **Redis y Postgres** (`scripts/up.py preparar`, más abajo).
6. **Imágenes.** `docker compose --profile stack build`. No las arranca.
7. **Contenedores.** `docker compose up -d`: `postgres`, `redis`, `web`,
   `stack-status` y `escritorio`.
8. **Salud y resumen.** Espera a los que estén en marcha. La interfaz es el
   escritorio, en `http://localhost:5174`. `web` sirve la API en
   `http://localhost:<PANEL_PORT>` (8090 si `.env` no lo cambia).

Las credenciales de terceros ya no se piden en este arranque. Se escriben en
Despliegue → Arranque y el botón **Arrancar el resto** ejecuta, desde
`stack-status`, `docker compose --profile stack up -d --no-build` con los
servicios del perfil por nombre (los lee antes con `config`). Si `up` falla
con «network … not found», ejecuta `compose rm -f` con esos servicios, que
solo quita los contenedores parados, y repite `up`. Un contenedor parado
conserva el id de una red que `make down`/`make up` pudo recrear. No se borra
antes de cada `up` para no perder la salida de un contenedor caído. Sin nombres,
Compose reconciliaría también el plano de control y podría recrear
`stack-status`, que es quien ejecuta la orden. Compose corre con un entorno
mínimo (`PATH`, `HOME`, `DOCKER_*` y `PWD` igual al directorio del repo): el
entorno del proceso gana a `--env-file`, y un `ENVIRONMENT` heredado taparía
el de `data/stack.env`. Un `make up` posterior no revive ese perfil.
Cada paso del arranque queda en el **log del arranque** (botón **Log** de la
barra del buscador; [ADR-0058](adr/0058-log-del-arranque.md)): los ficheros que
encuentra y sus claves (sin valores), el `PATH`, el ejecutable,
`docker compose version`, cada orden, cada línea de `compose up`, el código de
salida y la duración. El stdout de `config` no entra porque lleva los valores
interpolados, y el valor de cada clave secreta de `.env` o `data/stack.env`
(6 caracteres o más) sale como `•••`, igual que la contraseña de una URL con
credenciales. Un secreto que también sale en la ruta o en el nombre del
proyecto, o en el de un servicio, no se tapa y el log lo avisa. Al vencer los
300 s se mata el grupo de procesos de Compose entero. El log vive en la memoria de `stack-status` y guarda solo
el último arranque. La imagen de `stack-status` instala `docker-cli`, porque en
Debian 13 `docker.io` es solo el demonio, y el build falla si falta el cliente.

**Reinicio pendiente** ([ADR-0059](adr/0059-reinicio-pendiente-calculado.md)).
El panel de cambios del escritorio dice qué servidor hay que reiniciar tras
publicar un dial que solo cuenta al arrancar o guardar una clave de
`data/stack.env`, y lo hace con el botón **Reiniciar**. Lo calcula el servidor.
`stack-status` da la hora de arranque de cada contenedor y los nombres de las
variables cuyo valor ya no es el que daría hoy `compose config`. `web` lo cruza
con el historial de publicaciones. Si alguna variable cambió, el botón lanza
«Arrancar el resto», que recrea solo esos contenedores, porque `docker restart`
conserva el entorno viejo. Después reinicia los que solo tienen diales. `web`
no se reinicia desde ahí: el aviso da la orden `docker compose restart web`.
`uv run python scripts/up.py credenciales` sigue
existiendo para probar y guardar en el fichero cifrado; `make up` no lo llama.

- `make env` sigue descifrando `secrets/dev.env` a `.env`. `make up` ya no lo
  usa: fija `POSTGRES_PASSWORD` y quita de `.env` lo que ya guarda
  `data/stack.env`. El entorno del perfil `stack` es `data/stack.env`.
- La imagen trae `twg` siempre, con GitHub o con Bitbucket: el `Dockerfile` descarga
  `TWG_VERSION` (1.3.5) de `https://teamwork-graph.atlassian.com/cli/` y el build
  falla si el SHA256 no es el fijado (`TWG_SHA256_AMD64`, `TWG_SHA256_ARM64`). Subir
  de versión es cambiar los tres `ARG` con los valores de `SHA256SUMS-v<versión>`. Un
  `bin/twg` local sustituye a la descarga y no se comprueba.
- Las dos copias del `Dockerfile` llevan `references/` de `ce-code-review`: la
  etapa `escritorio-build` lo copia para la ayuda de cada nodo, y la etapa `app`
  lo deja en `/app/ce-code-review/references`. El worker y `web` no arrancan si
  falta un fichero, una etiqueta o un tramo de parche (059,
  [ADR-0076](adr/0076-lo-comun-primero-y-la-guia-al-final.md)). No lleva interfaz ni Node. El
  escritorio se construye en su etapa y lo sirve nginx. `web` sirve la API
  ([058](iniciativas/archivo/058-panel-de-control/spec.md), D12).
  Sí copia `tests/eval`: es el gold set que el escritorio puede lanzar
  ([ADR-0064](adr/0064-goldset-en-el-escritorio.md)). En el compose local,
  `web`, `worker` y `eval-worker` montan además `./tests/eval` en solo lectura
  encima de esa copia: un caso nuevo aparece sin reconstruir la imagen.
  `worker` y `eval-worker` no escriben ahí. `web` monta además
  `./tests/eval/gold` en escritura para hacer oficial una candidata
  ([ADR-0082](adr/0082-hacer-oficial-desde-el-escritorio.md)).
- `api` y `worker` llevan `restart: unless-stopped` y healthcheck. El del worker es
  el latido `/tmp/reviews-worker-heartbeat`: si tiene más de 60 s, el contenedor se
  considera enfermo.
- `make status` lee las credenciales de `.env` y de `data/stack.env` (gana el
  segundo). Lista cada servicio,
  la URL si publica puerto y, si no, la dirección de la red interna. Después recorre
  las variables con las que el agente habla con otros sistemas y marca cuáles están
  configuradas. Un secreto configurado se prueba con una lectura (`GET`, `SELECT 1`,
  `git ls-remote` o `twg bb repo get`): no imprime el valor ni encola una review. Un
  secreto compartido (webhook, decisión, sesión, bearer interno) vale cuando el
  servicio responde 401 sin él y deja pasar con él. Sale con código 1 si falta una
  credencial de un módulo activo o si la prueba la rechaza (401, 403 o el rechazo de
  `git`/`twg`). Sin red, un 408, un 429 o un 5xx no son un rechazo: la credencial
  queda «sin probar», con aviso, y `make up` ni la pide ni la vacía. Un módulo apagado
  (`LLM`, Teams, Claude, panel, clon del sandbox) no cuenta como fallo. Las pruebas
  de terceros (VCS, LLM, `NAN_API_KEY` contra `GET /v1/models` del clúster, Teams,
  registro y clones) viven en `scripts/credenciales.py` y son las mismas que usa
  `make up`.
- `scripts/sync-twg-credentials.sh` copia al `.env` la sesión `twg` de **tu**
  usuario. Es un atajo de desarrollo y **no** sirve para producción
  ([ADR-0012](adr/0012-vcs-tras-un-puerto.md)).

`docker compose up` sin perfil levanta el plano de control
([ADR-0056](adr/0056-el-escritorio-arranca-el-resto.md)). El perfil `stack`
agrupa `api`, `worker`, `fix-worker`, `eval-worker`, `sandbox-runner`,
`claude-runner`, el gateway, `analista` con su pasarela, `juez` y `teams-bot`. Qué motor usa una review lo decide el dial
`review_engine`, y que ese motor esté en marcha lo decide Arranque.

En un host con AppArmor, `claude-runner` arranca con el perfil
`agent-review-claude-runner` (versionado en `config/apparmor/`) y Docker no levanta
el contenedor si no está cargado. `make apparmor` lo comprueba desde el host y,
si falta o cambió, lo instala en `/etc/apparmor.d/` y lo carga desde un
contenedor de un solo uso con solo `MAC_ADMIN`, sin pedir contraseña. La imagen
(`agent-review-apparmor:local`, de `image/apparmor/`) se construye ahí mismo la
primera vez, y para eso necesita red. Si el perfil no compila,
`/etc/apparmor.d/` no cambia. Con Docker rootless, o si el contenedor falla, el
script sale con error y dice las dos órdenes de `sudo` que hacen lo mismo. Sin
AppArmor no hace nada ([ADR-0040](adr/0040-perfil-apparmor-del-runner.md),
[ADR-0057](adr/0057-apparmor-sin-sudo.md)). `make up` lo ejecuta en el paso 3. Un despliegue sin el Makefile ejecuta
`scripts/apparmor-claude-runner.sh` antes de `docker compose up`.

`CLAUDE_RUNNER_URL` (el DNS interno `http://claude-runner:8098`) y
`CLAUDE_RUNNER_TOKEN` salen de `secrets/dev.env` (§3) y son los mismos en todas
las máquinas. El panel no tiene token de entrada: la primera visita crea el
usuario ([043](iniciativas/archivo/043-usuarios-del-panel/spec.md)). `CLAUDE_GIT_TOKEN` se deja vacío: el
checkout reutiliza `GITHUB_TOKEN` o `TWG_BBC_TOKEN`
([ADR-0032](adr/0032-clonado-claude-con-el-token-de-vcs.md)).

El paso 5 de `make up` (`scripts/up.py preparar`) evita perder estado. Antes, el
paso 4 copia `pg_data` a `data/postgres` si la carpeta aún no tiene datos:

- **Redis.** Si `redis_data` no tiene aún la marca `.migrado-037`, copia el
  `dump.rdb` del volumen anónimo del contenedor anterior, lo carga sin AOF y activa
  AOF en caliente. Arrancar directamente con `--appendonly yes` sobre ese
  `dump.rdb` lo ignoraría y Redis empezaría vacío. La marca se escribe al final: si
  la copia falla a medias, `redis_data` se borra y el siguiente `make up` lo vuelve
  a intentar. El volumen anónimo no se borra. `make reset` y `make smoke` hacen
  este paso antes de levantar Redis. La primera vez tras 037, arranca con `make up`
  y no con `docker compose up` a secas: compose crearía `redis_data` vacío y el
  estado del volumen anónimo ya no se copiaría.
- **Postgres.** Los datos están en `./data/postgres` (uid 70 dentro de la
  imagen). `make down` no borra esa carpeta. Una base ya inicializada ignora
  `POSTGRES_PASSWORD` del entorno: se prueba por la red de Compose y, si no
  coincide, `ALTER ROLE` por el socket local. Las migraciones solo corren si su
  versión no está en `schema_migrations`, que vive en la misma carpeta, y las
  semillas no sustituyen una clave ya publicada.

`make permisos` devuelve a tu usuario, con `chown` desde un contenedor de un
solo uso, lo que sea de root en `var/` y `data/`, salvo `data/postgres`, que
sigue siendo del uid 70. Si Docker dejó una carpeta vacía en lugar de
`data/stack.env`, la borra; si tiene contenido, te la devuelve, no la borra y lo
avisa. Dice qué ha cambiado. Hace falta porque los
servicios del perfil `stack` corren como root y escriben en `./var`.

**Actualizar un clon anterior a la 051.** Hasta la 051, `var/` no venía con el
repo y Docker la creaba como root al montarla. Ahora git tiene que escribir
`var/.gitkeep` dentro, y con la carpeta de root el `git pull` o el
`git checkout` fallan con `unable to create file var/.gitkeep` y dejan el árbol a
medias. `make permisos` todavía no existe en ese punto. Antes de actualizar,
devuelve la carpeta desde un contenedor:

```bash
docker run --rm -v "$PWD/var:/r" redis:7-alpine chown "$(id -u):$(id -g)" /r
```

Si el pull ya falló, ejecuta lo mismo y después
`git reset --hard origin/<rama>` (descarta lo que no esté en un commit). Luego,
`make permisos` devuelve lo de dentro.

`make down` para los contenedores, también los del perfil `stack`
(`--profile stack --remove-orphans`: sin el perfil, Compose no los incluye y
los deja en marcha), y el Vite de `make escritorio-dev`, y **no borra**
`data/postgres` ni el volumen
`redis_data`. `make reset` borra las reviews
y conserva la configuración. Pide escribir el nombre del proyecto, para los
servicios de la aplicación y vacía las tablas de checkpoints, todas las claves de
Redis salvo `reviews:teams:channel` y `reviews:teams:threads`, y los volúmenes
`claude_artifacts` y `claude_checkout`. Conserva `panel_config`, su historial y
`schema_migrations`, el
volumen `claude_session` (token y destino de Claude) y `gateway_token`. Después
vuelve a levantar. `docker compose down -v` sí lo borra todo: diales, sesión de
Claude, canal de Teams y reviews.

`claude-runner` está levantado con cualquier motor; con el motor `llm` publicado el
worker no lo llama. El servicio no hereda el `.env`: no recibe el token con el que el worker publica. Su volumen de
checkout no es el clon *bare* del `sandbox-runner`. La sesión de Claude es un
fichero en el volumen `claude_session`, montado por este servicio y por el
panel; el worker no lo monta.

### Servicios de compose

| Servicio | Puerto | Monta | Notas |
|---|---|---|---|
| `api` | `8000` publicado | `./var` (lectura y escritura) | Deposita los artefactos. `GET /profile/{repo}` lee el perfil publicado de Postgres |
| `worker` | — | `./var` (solo lectura); `./tests/eval` (solo lectura); volumen `claude_artifacts` en `/var/claude-artifacts`; `vcs_token` en `/var/vcs-token` (lectura) | Necesita `twg` en la imagen si el proveedor es `twg`. `CLAUDE_GIT_TOKEN` llega vacío. No monta `claude_session`. Monta `vcs_token` en solo lectura: si hay fichero, ese token sustituye a `TWG_BBC_TOKEN` en cada llamada a `twg` ([047](iniciativas/archivo/047-credenciales-que-caducan/spec.md), [ADR-0054](adr/0054-el-token-de-twg-se-sustituye-en-caliente.md)). `CLAUDE_ARTIFACT_ROOT` apunta al volumen: `./var` es `:ro` y no admite un montaje anidado |
| `eval-worker` | — | `./tests/eval` (solo lectura) | Ejecuta las medidas del gold set que encola el escritorio (`reviews:evals`), de una en una, con el mismo `run_eval()` que `make eval` ([ADR-0078](adr/0078-el-gold-set-se-opera-desde-el-escritorio.md)). Lee `data/stack.env`, porque medir en vivo y regrabar necesitan la clave del modelo (`LLM_API_KEY`). El resto de los secretos de ese fichero llegan vacíos: no clona, no publica, no avisa, no decide, no habla con el clúster ni con el runner y no traza. Un secreto nuevo de `data/stack.env` se añade vacío en su `environment` (`test_compose` lo comprueba). Espera a que Redis responda antes de leer la cola; mientras tanto no escribe el latido. Escribe corridas y candidatas en Postgres, nunca en `tests/eval`. Si se reinicia con un trabajo a medias, al arrancar lo manda a `reviews:evals:dead` y no lo repite. Latido `/tmp/reviews-eval-worker-heartbeat` (60 s) |
| `fix-worker` | — | — | Consume la wave y verifica. **Sin** `env_file`: solo recibe las variables que lee (Redis, runner, timeouts). El perfil del repo y los intentos de la wave llegan dentro de cada job, sellados por el worker con lo publicado (040). **Sin** `docker.sock`, credenciales de VCS, Postgres, clave del LLM ni `REVIEWS_DECISION_TOKEN` |
| `web` | `8090` en la red; en el host, `PANEL_PORT` | `./tests/eval` (solo lectura); `./tests/eval/gold` (escritura, 089); volumen `claude_session` en `/var/claude-session` y `vcs_token` en `/var/vcs-token` | API del panel (la interfaz es el servicio `escritorio`): lee estado de Redis, el recorrido del checkpointer, publica los diales (027) y lanza reviews con la URL del PR ([ADR-0029](adr/0029-lanzamiento-desde-el-panel.md)). Valida al publicarlos los diales documento (política, registro de modelos y perfil) con los mismos cargadores que el worker; no monta `config/`. **Sin** `env_file`: no recibe credencial de VCS ni clave del LLM, pero sí el nombre del repo (`VCS_PROVIDER` y `BITBUCKET_*` o `GITHUB_OWNER`/`GITHUB_REPO`, sin token) para rechazar la URL de otro repo. Escribe la sesión de Claude (0600) y, en el volumen `vcs_token`, el token de twg sustituido. No recibe `TWG_BBC_TOKEN`. No recibe diales: los lee de Postgres (039) |
| `teams-bot` | `3978` solo interno | — | Consume la outbox y sirve `POST /api/messages`. **Sin** `ports` (el ingress/TLS lo publica) ni `env_file`: solo recibe Redis e identidad del bot. **Sin** credenciales de VCS, LLM ni Postgres |
| `sandbox-runner` | `8099` solo interno | `/run/user/1000/docker.sock` (demonio **rootless** propio) | Se construye con `SANDBOX_RUNNER=true`; recibe `TWG_BBC_TOKEN` vacío. No lee Postgres ni `config/`: el perfil llega en cada `POST /verify` y el veto de rutas, en `POST /workspaces`. Una verificación sin perfil usa el de fábrica y lo avisa en el log; un workspace sin veto, el del código |
| `claude-runner` | `8098` solo interno | `claude_checkout` en `/var/claude-checkout`; `claude_session` en `/var/claude-session`; `vcs_token` en `/var/vcs-token` (lectura); `gateway_token` en `/run/gateway` (solo lectura) | Imagen de la etapa `claude-runner`: instala siempre el paquete apt `claude-code` y el comando del PATH es `claude` (`CLAUDE_BIN`). Si falta, el proceso no arranca. El resto de servicios usa la etapa `app`, sin el CLI. Checkout de solo lectura y subproceso `claude`, con `DISABLE_UPDATES=1` para no sustituir ese binario. **Sin** `env_file`. Recibe el token de VCS solo para el `fetch` y lo retira del entorno antes de servir; el subproceso `claude` no lo hereda. `CLAUDE_GIT_TOKEN` es un override de solo lectura; vacío, usa `GITHUB_TOKEN` o el fichero de `vcs_token` si existe y, si no, `TWG_BBC_TOKEN`. El worker recibe `CLAUDE_GIT_TOKEN` vacío. `GET /session` responde `{"active", "reason"}`: con Anthropic, si el fichero sigue vigente (lo retira si caducó; `reason` `session`); con el clúster, si el gateway da health (`reason` `gateway`). `POST /session/check` (bearer del runner o `CLAUDE_CHECK_TOKEN`) prueba un token con una llamada real de un turno, sin herramientas y con un estado del CLI aparte, y responde `{"valid", "detail"}`; cuerpo `{"token"}` o vacío para el guardado. No borra nada. Un `POST /run` que cae sin motivo clasificado, con Anthropic, repite esa prueba. Si la prueba rechaza el token, y el fichero sigue guardando ese mismo token, retira la sesión y responde `409` (el worker aparca como `session` sin gastar intento). Un tiempo agotado, una salida sin evento `result`, un 429 o 5xx de la API o el cupo no hablan del token: la sesión se queda y la caída sigue siendo un `502`. Instala también `bubblewrap` y `socat`; si faltan, el proceso no arranca. La config del CLI exige el sandbox, con `enableWeakerNestedSandbox` porque Docker no deja montar un `/proc` nuevo, y la imagen trae la skill `ce-code-review`. El servicio lleva `seccomp=unconfined` y el perfil AppArmor propio `agent-review-claude-runner`: el perfil por defecto de Docker impide el user namespace de `bwrap`, `unconfined` deja que el perfil `bwrap` de Ubuntu le quite las capacidades, y la jaula de `Bash` es ese sandbox ([ADR-0033](adr/0033-skill-fuera-del-nucleo.md), [ADR-0040](adr/0040-perfil-apparmor-del-runner.md)). Espera a `nan-gateway-token`, no a `nan-gateway`: con Anthropic el gateway no hace falta, y con el clúster `GET /session` mira su health antes de cada review |
| `nan-gateway` | `4000` solo interno | `config/nan-gateway.yaml` y el entrypoint, solo lectura; `gateway_token` en `/run/gateway`; `gateway_egress` en `/run/egress` | LiteLLM `v1.106.6` (ni `latest` ni 1.82.7/1.82.8). Traduce `/v1/messages` a `api.nan.builders`. **Sin** `ports` y **sin** `env_file`. Solo recibe `NAN_API_KEY` (si está vacía, usa `LLM_API_KEY`) y el `master_key` del volumen. No tiene `NET_ADMIN`. `LITELLM_LOCAL_MODEL_COST_MAP=True`: el mapa de precios va en la imagen y no sale a GitHub. Un 429 del clúster se reintenta tres veces dentro de la llamada. Sin `NAN_API_KEY` ni `LLM_API_KEY` no arranca: así no da health y las reviews esperan paradas en vez de fallar contra el clúster |
| `nan-gateway-egress` | — | `gateway_egress` | Comparte el netns de `nan-gateway` y es el único con `NET_ADMIN`. Cierra `OUTPUT` salvo loopback, el DNS de su `/etc/resolv.conf` (en Compose, `127.0.0.11`), el 53 de los servidores a los que ese resolver reenvía (la línea `# ExtServers:` que escribe Docker, sin los `host(...)`) y el 443 de `api.nan.builders` (IPv4 e IPv6). El reenvío sale desde este netns: con `dns` fijado en `/etc/docker/daemon.json`, sin ese 53 nada externo resuelve. Al arrancar borra `/run/egress/ready`; cuando las reglas están puestas escribe en ella el id de su netns (`readlink /proc/self/ns/net`). El entrypoint del gateway solo arranca LiteLLM si la marca nombra su propio netns: una marca de un arranque anterior, que sigue en el volumen, no vale. Si `api.nan.builders` no resuelve, reintenta cada 5 s sin escribir la marca; si entretanto el gateway se reinicia y su netns se queda sin interfaces, sale. Cada 60 s vuelve a resolver: llena la cadena en reserva (`NAN_EGRESS_A` o `_B`) y cambia el salto de la regla 1 de `OUTPUT` de una vez, sin un instante sin reglas. Si el gateway se reinicia, este proceso se queda en un netns sin interfaces, sale, y `restart` lo une al nuevo |
| `analista` | — | `analista_data` en `/var/analista`; `claude_session` en `/var/claude-session`, `analista_gateway_token` en `/run/analista-gateway` y `analista_egress` en `/run/egress`, los tres en solo lectura | Claude Code cambia el grafo en su propio clon y abre un PR ([090](iniciativas/archivo/090-analista-desde-el-escritorio/spec.md), [ADR-0084](adr/0084-el-analista-en-su-contenedor.md)). Imagen de la etapa `analista`: `claude-runner` con `uv`, Node, `make` y `rg`, para correr `make ci`. El proceso es root, sin `DAC_OVERRIDE`, y Claude corre como `claude` (uid 10001), sin pedir permiso y sin ver los secretos. **Sin** `env_file`, `docker.sock` ni el repo del host. Solo él recibe `ANALYST_GITHUB_TOKEN`; no recibe la clave del LLM. Latido `/tmp/reviews-analista-heartbeat`. Al arrancar cierra como `fallida` la sesión que quedó a medias |
| `analista-gateway` | `4100` solo interno | `analista_gateway_token` en `/run/analista-gateway` (solo lectura) | La pasarela de esas sesiones. Pone `LLM_API_KEY`, cuenta cada llamada antes de enviarla y responde `402` al llegar al tope. Un `429` del proveedor lo espera y lo repite hasta cuatro veces, sin contarlo otra vez. La cuenta y las claves de sesión viven en memoria: una sola réplica, y reiniciarla deja sin clave a la sesión en curso |
| `analista-egress` | — | `analista_egress` (tmpfs) en `/run/egress` | Comparte el netns de `analista` y es el único con `NET_ADMIN`. Al uid de `claude` le corta las redes privadas (Redis, Postgres, el resto del stack y el host) y le deja la pasarela, el DNS e Internet. Escribe el id de su netns en `/run/egress/ready`; sin esa marca, una sesión no lanza a Claude |
| `juez` | — | `analista_data` en `/var/analista`, `analista_gateway_token` en `/run/analista-gateway` y `juez_egress` en `/run/egress`, los tres en solo lectura | Mide la rama del analista antes de abrir el PR, con el harness de su propia imagen ([ADR-0084](adr/0084-el-analista-en-su-contenedor.md)). El proceso es root y lee la base; el grafo de la rama corre en un hijo con otro usuario (`juez`, uid 10002), sin base, sin git y con los casos sin etiquetas: la carpeta `tests/eval/gold` de la imagen es solo de root. Sistema de ficheros de solo lectura y `/tmp` en memoria: no deja nada en disco. **Sin** `env_file`, el token de GitHub ni la clave del LLM. Latido `/tmp/reviews-juez-heartbeat`. Al arrancar contesta «no juzgada» al encargo que quedó a medias |
| `juez-egress` | — | `juez_egress` (tmpfs) en `/run/egress` | El mismo script que `analista-egress`, en el netns de `juez` y con `EGRESS_ONLY_GATEWAY=1`: al hijo le queda la pasarela y nada más. Ni Internet, ni DNS, ni loopback |
| `analista-gateway-token` | — | `analista_gateway_token` | De un solo uso: crea la clave con la que `analista` abre y cierra sesiones en la pasarela, en `0600`. Borrar el volumen la rota |
| `escritorio` | `5174` publicado | el `dist` dentro de la imagen | Nginx sirve el escritorio, que es la interfaz, y reenvía `/api`, `/config` y `/healthz` a `web` |
| `postgres` | — | `./data/postgres` | Checkpoints, diales publicados, cuentas y `schema_migrations`. Sobrevive a `make down` |
| `redis` | — | volumen `redis_data` en `/data` | Sin auth; solo red interna. `--appendonly yes`: colas, pausas, DLQ, historial y el canal de Teams sobreviven a recrear el contenedor |
| `stack-status` | `8097` solo interno | `/var/run/docker.sock`; el repo en la misma ruta del host, solo lectura; `.git` y `tests/eval/gold` en escritura; `~/.gitconfig` y `known_hosts` en solo lectura; el agente SSH | Lista los contenedores, reinicia la lista blanca, lee el log de esa misma lista (`GET /stack/{servicio}/logs`, [ADR-0060](adr/0060-log-de-cada-contenedor.md)), arranca el perfil `stack` con un argv fijo y dice qué contenedor tiene un reinicio pendiente (`GET /stack/pending`, [ADR-0059](adr/0059-reinicio-pendiente-calculado.md)). Hace el commit de una grabación oficial y el push de la rama ([ADR-0082](adr/0082-hacer-oficial-desde-el-escritorio.md)), y da la huella del código y de los prompts de la rama (`GET /gold/code-digest`, [ADR-0086](adr/0086-solo-se-hace-oficial-lo-medible.md)) ([ADR-0051](adr/0051-el-panel-no-monta-el-socket.md), [ADR-0052](adr/0052-reinicio-de-un-servicio.md), [ADR-0056](adr/0056-el-escritorio-arranca-el-resto.md)). **Sin** `ports` y **sin** `env_file`. Quita todas las capacidades salvo cuatro. `DAC_READ_SEARCH`: corre como root y sin ella no lee `.env` ni `data/stack.env`, que son `0600` del usuario del host. `SETUID`, `SETGID` y `KILL`: git corre con el UID y el GID del dueño del repo, y hay que poder pararlo. No reenvía la API de Docker. `web` le pregunta con `STACK_STATUS_URL` y no monta el socket. No está en la red `reviews`. El operador arranca el resto con `POST /api/stack/up`, reinicia con `POST /api/stack/{servicio}/restart` y lee el log con `GET /api/stack/{servicio}/logs`; un lector recibe `403` en el reinicio y en el log |

> El socket del runner es el del demonio rootless del **UID 1000** del host. Si el
> runner corre con otro usuario, hay que ajustar la ruta en `docker-compose.yml`.

### Grabar la grabación completa

`make eval-completa` graba en vivo, por caso, todo lo que el grafo `llm` podría
hacer y deja una **grabación candidata** (088 D2). Pide el stack. La orden, el
aviso de llamadas y cómo promoverla están en [§5](#5-api-y-cli).

### Medir el verificador

`scripts/medir_verify.py` vuelve a correr el nodo `verify` con los candidatos de una
review guardada, una vez por cada ancho de `verifier_max_concurrent`, e imprime una
línea JSON por corrida: pared, candidatos, tokens, caché, lecturas y veredictos
([080](iniciativas/archivo/080-consumo-de-la-review/spec.md)). Lee el último checkpoint del
hilo y no escribe en él ni publica. Sí llama al modelo: cada corrida gasta de un
contador del verificador propio (otro `pipeline_id`, así que otra `review_key`).
Necesita la red de la pila; con el código del árbol de trabajo encima del de la
imagen:

```bash
docker compose run --rm --no-deps -T \
  -v "$PWD/src:/app/src:ro" -v "$PWD/scripts:/app/scripts:ro" \
  -e PYTHONPATH=/app/src worker \
  python scripts/medir_verify.py --hilo '<thread_id>' --anchos 1,3
```

Con `--desde-hallazgos` vuelve a anclar lo que escribieron las personas y repite también
`merge`, el agrupador y `policy`. `scripts/medir_review.py --hilo '<thread_id>'` se lanza
igual y repite la review entera sobre el diff guardado, sin comentarios de review y sin
escribir en el PR ni en el hilo; gasta lo que una review completa. Las dos dejan en
`por_hallazgo` el veredicto, su motivo, sus citas y lo que hizo la política, y
`medir_review.py` añade la profundidad, su motivo y las personas que corrieron
([098](iniciativas/archivo/098-anclar-unir-y-despues-descartar/spec.md) D14–D16).

### Sacar pistas del maestro

`make eval-maestro` compara una review `claude` y una `llm` del mismo PR y
commit, y da sus **pistas** (088 D8). Corre en un contenedor de un solo uso de
`eval-worker`, como `make eval-promover`; la orden y sus salidas están en
[§5](#5-api-y-cli).

### Barrer la grabación completa

`make eval-barrido` mide sin red las variantes de roster, verificador, política,
cupo e inline sobre `recorded_completa.json` (088 AF17). No pide el stack. La
orden y la tabla están en [§5](#5-api-y-cli).

### Examinar un nodo

`make eval-examen NODO=… CANDIDATA=…` pone ese nodo en vivo, reproduce el resto
desde `recorded_completa.json` y repite *k* pasadas (088 AF20). Gasta modelo.
La orden y el veredicto con ruido están en [§5](#5-api-y-cli).

### Apartar un caso del gold set

`make eval-apartar CASO=<dir>` guarda en Postgres un **caso apartado**, uno que
el analista no ve (088 D7 y D11), desde un directorio de fuera del repo. Corre
en un contenedor de un solo uso de `eval-worker`, como `make eval-promover`; la
orden y sus salidas están en [§5](#5-api-y-cli). `make eval-apartados` mide
esos casos y los vistos, y solo escribe cifras agregadas y el veredicto.

---

## 2. Configuración

`.env` tiene `POSTGRES_PASSWORD` y lo que lea Compose para el plano de control
(`COMPOSE_PROJECT_NAME`, `PANEL_PORT`); `make up` quita de ahí las claves que ya
están en `data/stack.env`. El perfil `stack` lee `data/stack.env`,
que escribe Despliegue → Arranque y no entra en git ni en `panel_config`
([ADR-0056](adr/0056-el-escritorio-arranca-el-resto.md)). `secrets/dev.env` sigue
versionado y cifrado (iniciativa 035): la primera vez que no existe
`data/stack.env`, `make up` importa de ahí las claves que pueda descifrar. Los
**diales** (motor, modelos, topes y palancas de una review, techo y política de autonomía, registro de modelos, perfil del repo y ajustes de operación) no son variables: viven en
Postgres y se publican desde `/config` o el escritorio (§2, «Diales»,
[ADR-0044](adr/0044-los-diales-viven-en-la-base-de-datos.md)). Una
variable vacía es «sin configurar» y el arranque fail-closed ya la trata así; el
placeholder histórico `change-me` cuenta igual (`settings.is_missing`).
`make env-check` (en `make ci`, sin llave) comprueba que ninguna clave quedó sin
clasificar, que ningún secreto viaja en claro y que ningún dial está en el fichero.
El menú Despliegue del escritorio las agrupa. Las que el worker o el panel leen
de Postgres son diales (migración `0012`, sección «Diales»): publicarlas cambia
el siguiente trabajo, o el siguiente arranque si el proceso solo las mira al
empezar. Un secreto, la URL de Postgres o Redis, un puerto y una ruta que Compose
fija dentro del contenedor siguen en el entorno. El worker anuncia esa foto en
`reviews:worker:deployment` ([arquitectura §5](arquitectura.md#5-claves-y-almacenes));
un secreto no viaja, la fila dice si está puesto.
La política de autonomía, el registro de modelos y el perfil del repo tampoco son
ficheros: son **diales documento** (§2, «Diales documento», [ADR-0046](adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md)).
En `config/` solo quedan `envs.yaml` (§3.1), `nan-gateway.yaml` y el perfil
AppArmor.

### Variables por tema

| Tema | Variables (valor por defecto) |
|---|---|
| Entorno | `ENVIRONMENT` (`development`; `production` activa el *fail-closed*), `LOG_LEVEL` (`INFO`) |
| Motor `claude` | El motor y los modelos son diales (`review_engine`, `llm_model_<rol>`, `claude_model`; ver «Diales»). `claude` compila el otro grafo ([025](iniciativas/archivo/025-revisor-claude-cli/spec.md)): el worker llama al `claude-runner` antes del grafo, guarda el stdout si es una lista de hallazgos y no vuelve a llamar si ese `head_sha` ya es válido con la misma plantilla. Sin sesión, el job pasa a `reviews:claude:parked` y el bucle sigue (una reanudación con decisión no). El job que agota el cupo de Anthropic parkea y no se reintenta; los siguientes esperan como `quota-wait` hasta que caduca el aviso. Un 429 del clúster no es ese cupo: el gateway lo reintenta tres veces dentro de la llamada y, si sigue, ese job y los siguientes esperan 300 s como `cluster-wait`, sin gastar intentos. Con el gateway caído esperan como `gateway` y vuelven cuando responde ([ADR-0038](adr/0038-el-cluster-se-espera.md)). `CLAUDE_ARTIFACT_ROOT` (`var/claude`): JSON ya validado. `CLAUDE_RUNNER_URL` (Compose: `http://claude-runner:8098`). El sandbox de red es obligatorio. Con Anthropic el único dominio es `api.anthropic.com`; con un modelo del clúster, el nombre del gateway. `CLAUDE_GATEWAY_URL` (`http://nan-gateway:4000`) y `CLAUDE_GATEWAY_TOKEN` (vacío: lee `CLAUDE_GATEWAY_TOKEN_FILE`, que Compose fija en `/run/gateway/token`) solo entran en el hijo cuando el destino es el clúster. `CLAUDE_GATEWAY_MODEL` (`deepseek-v4-flash`) es el modelo con el que el worker sondea el gateway para soltar lo aparcado como `gateway`; no elige el modelo de una review. `NAN_API_KEY` no sale de `nan-gateway`. La ficha sigue la conversación por SSE y la descarga entera con sesión ([ADR-0033](adr/0033-skill-fuera-del-nucleo.md)). `CLAUDE_BIN` (`claude`; la imagen lo instala con el paquete apt `claude-code`). `CLAUDE_WORKSPACE_ROOT`: árbol del servicio, distinto del clon *bare*. `CLAUDE_SESSION_PATH` y `CLAUDE_SESSION_TTL_S` (0): fichero de sesión y techo en segundos que anota quien lo escribe; 0 es sin caducidad, y el token vale mientras una llamada real funcione (037 D7). `PANEL_PUBLIC_URL`: enlace del aviso |
| VCS | El repo, `TWG_BIN`, `TWG_SITE`, `TWG_USER`, `TWG_TIMEOUT_S` y `GITHUB_API_URL` son diales de Despliegue → Repositorio (migración `0012`). De fábrica apuntan al despliegue de referencia: GitHub `pcgarat/agent-review-langgraph` y Bitbucket `cqm/emotivoo-v2` en `cqm.atlassian.net`. En el entorno quedan `VCS_PROVIDER` (`github` de fábrica; lo lee también el runner) y los tokens: `TWG_BBC_TOKEN`, `TWG_TOKEN`, `GITHUB_TOKEN`. Repositorio tiene arriba el bloque **Proveedor**: un selector Bitbucket o GitHub y el token del elegido. No son diales ni van a Postgres: salen en el panel de cambios como «Repositorio · data/stack.env» y «Publicar» los escribe en `data/stack.env` antes de publicar los diales; si esa escritura falla, no se publica nada, y si fallan los diales después, el aviso dice que el fichero sí se guardó. «Salir» los olvida: un token sin publicar no pasa a la sesión siguiente. Después, el panel avisa de los servicios que hay que volver a crear. El token no se enseña en el panel. Debajo enseña los diales del proveedor elegido, aunque el que corre sea otro ([053](iniciativas/archivo/053-selector-de-proveedor-vcs/spec.md)). `TWG_TOKEN` sigue en Arranque. `web` no recibe `VCS_PROVIDER` por entorno: lo lee de `data/stack.env` en cada lanzamiento, con la identidad publicada. `TWG_BBC_TOKEN_FILE` (`/var/vcs-token/twg-bbc-token`) es la ruta del fichero que, si existe, sustituye al token de arranque; Compose la fija y no es un secreto ([047](iniciativas/archivo/047-credenciales-que-caducan/spec.md)). Con el orquestador encendido, GitHub lee los comentarios de review del PR (`review_comments`); Bitbucket responde que no se sabe y `previous_comments` no entra |
| Infraestructura | `REDIS_URL`, `DATABASE_URL`, `POSTGRES_PASSWORD` |
| Ingesta | `TOOLING_WEBHOOK_SECRET`, `TOOLING_OUTPUT_TEMPLATE` (`var/tooling/{pr_id}/{head_sha}/{tool}.json`), `TOOLING_OUTPUT_ROOT` (`.`), `EXPECTED_TOOLS` (`phpstan`; manda el perfil salvo override explícito), `INGEST_TTL_READY_S` (1200), `INGEST_TTL_PENDING_S` (86400), `MAX_TOOLING_PAYLOAD_BYTES` (5 MiB) |
| Canal (Teams) | El interruptor es el dial `teams_enabled` («Diales»). `TEAMS_CHANNEL_ID` (vacío: lo captura la primera actividad de tipo `channel`; con valor, solo ese id se recuerda y acepta acciones, [ADR-0043](adr/0043-canal-de-teams-fijado.md)), `TEAMS_NOTICES_KEY` (`reviews:notices`), `TEAMS_BOT_ID` / `_TENANT_ID` / `_TOKEN` (identidad del bot; el tenant también filtra las acciones de tarjeta, §5), `TEAMS_BOT_PORT` (3978), `TEAMS_BOT_SHARED_SECRET` (bearer de `/healthz`). El intervalo de lectura es el dial `teams_bot_poll_s` (5) |
| Trazas (079) | El interruptor es el dial `langsmith_enabled` («Diales»). `LANGSMITH_API_KEY` es la única variable: el proyecto, la región, el contenido y el enlace son diales de Despliegue → Trazas. La clave es de tipo «Tracing Only» (§3) |
| HITL | `REVIEWS_DECISION_TOKEN`. El TTL de la decisión y la retención son diales. En el escritorio están en Revisión → Vida de una revisión, junto con la caducidad de una cancelación |
| Handoff E7 | `FIX_VERIFY_TTL_S` (7200: una wave sin resolver vence → `NOT_VERIFIABLE`), `FIX_POLL_S` (5), `FIX_SWEEP_S` (30), `FIX_WAIT_MAX_AGE_S` (259200: poda de hilos `fix_wait` vencidos, nunca `human`) |
| Progreso y panel (019) | `PROGRESS_ENABLED` (`true`: activa el progreso del worker en Redis, cierra D16), `PROGRESS_TTL_S` (3600), `PROGRESS_KEY` (`reviews:active`; el panel de operación lee de aquí el nodo en curso), `CANCEL_TTL_S` (604800: vida de la marca de cancelación, que queda como *tombstone* tras abortar; debe superar el dial `decision_ttl_s`, que no lo comprueba nadie: ver [arquitectura §7](arquitectura.md#7-deuda-y-discrepancias-conocidas)) |
| Panel (019, 043) | `PANEL_ENABLED` (`true`; lo mira el diagnóstico; la entrada es una cuenta, no un secreto), `PANEL_PORT` (8090): en `.env`, solo el puerto del host; dentro de la red `web` escucha siempre en 8090, que es a donde llaman nginx y `make status`. `SANDBOX_CONSOLE_BUFFER_LINES` (2000). `SANDBOX_RUNNER_URL` la fija Compose en `http://sandbox-runner:8099`. `SANDBOX_CONSOLE_TOKEN` y `CLAUDE_CHECK_TOKEN` los lee `web` de `data/stack.env` en cada uso; sin el bearer la consola da `404`. Quien entra y su rol viven en Postgres |
| Contenedores (045) | `STACK_STATUS_URL` (vacío: el panel no pregunta y Servidores dice «Sin lectura»; Compose la fija en `http://stack-status:8097`), `STACK_STATUS_PORT` (8097), `STACK_STATUS_SOCKET` (`/var/run/docker.sock`) y `STACK_ENV_FILE` (vacío: `GET`/`POST /api/stack/env` dan `503`; Compose la fija en `/var/desk/stack.env` en `web` y en la ruta del host en `stack-status`; `web` monta la carpeta `./data` y, si el fichero falta, lo crea al arrancar, en 0600 y del dueño de la carpeta). `stack-status` lee además `STACK_COMPOSE_DIR`, `STACK_COMPOSE` y `STACK_DOTENV`, que Compose fija. No van en `secrets/dev.env`: no son secretos y el valor de Compose basta. `ENVIRONMENT` del perfil sale de `data/stack.env`; el de `web` y `stack-status`, de `.env` o del entorno de `make up` |
| Razonamiento (021) | `REASONING_STREAM_ENABLED` (`true`: el worker escribe en Redis lo que razonan los revisores en cada lote y el panel lo muestra en vivo en el detalle de la review), `REASONING_TTL_S` (864000: 10 días), `REASONING_MAX_BYTES` (10485760: tope aproximado por review) |
| LLM | `LLM_API_KEY` (la clave que referencia el registro de modelos con `${LLM_API_KEY}`). El interruptor (`llm_reviewer_enabled`), el registro (`models_registry`), los topes, los lotes y el verificador son diales: «Diales» |
| Fix y sandbox | El interruptor es el dial `sandbox_enabled`. `SANDBOX_RUNNER_URL` (p. ej. `http://sandbox-runner:8099`), `SANDBOX_RUNNER_TOKEN`, `SANDBOX_GIT_TOKEN`, `SANDBOX_REGISTRY_HOST`/`_USER`/`_TOKEN`, `SANDBOX_DOCKER_BIN`, `SANDBOX_TIMEOUT_S` (1200; manda el perfil), `SANDBOX_WORKSPACE_TTL_S` (1800: TTL de un workspace de lectura), `SANDBOX_MAX_WORKSPACES` (4: tope de clones abiertos a la vez), `FIX_RECIPES` (solo si no hay perfil). La entrega, el tope de líneas y los intentos de un parche son diales. En el escritorio, el formato, el tamaño, las comprobaciones y el cierre de un parche están en Grafo → Parches; el interruptor y el runner, en Despliegue → Sandbox. El token del registro solo se entrega a `SANDBOX_REGISTRY_HOST` ([ADR-0049](adr/0049-lo-publicado-no-redirige-un-secreto.md)) |
| Handoff (fix-worker) | `REDIS_URL` (cola), `SANDBOX_RUNNER_URL`/`_TOKEN`, `FIX_VERIFY_TTL_S` (7200), `FIX_POLL_S` (5), `FIX_SWEEP_S` (30). Los intentos de una wave llegan en el job (`FixJob.max_attempts`) |
| Panel, diales (027, 039) | Los diales no son variables: «Diales» |
| Retiradas (040) | `PANEL_CONFIG_LOCK`, `MAX_AUTONOMY_OVERRIDE`, `AUTONOMY_CONFIG`, `MODELS_CONFIG`, `REPO_PROFILE_CONFIG`, `LLM_MODEL` y `LLM_BASE_URL` (`settings.RETIRED_VARIABLES`). Si siguen en el entorno se ignoran con un aviso que dice qué dial las sustituye, y `make env-check` las rechaza en `secrets/dev.env` |

### Diales (027, 039, 040)

Los diales viven en Postgres (`panel_config`), no en el entorno
([ADR-0044](adr/0044-los-diales-viven-en-la-base-de-datos.md)). `Settings` declara
cada uno con su tipo y su default del código, pero sus fuentes de entorno los
descartan: una variable con el nombre de un dial se ignora y deja un aviso en el log.
`make env-check` la rechaza en `secrets/dev.env`.

El documento guardado lleva **todos** los diales. La migración `0002` lo sembró el
2026-12-04 con lo que había publicado y, si no, con el `.env` de entonces; `0003`–`0007`
añadieron el 2026-12-05 el techo de autonomía, los diales de «Operación» y tres
diales documento; `0008` sembró los textos de cada rol, `0009` añade las personas
de `ce-code-review`, `0011` añade la clave `persona`, `0015` saca la lente de
`instructions` a la clave `lens`, `0018` sustituye el contrato de fábrica que aún
anuncia un tope de hallazgos y siembra los diales del cuaderno y de `read_diff`,
y `0019` deja en cada persona solo la guía. `0010` impide que un `UPDATE` borre claves que el escritor no
envió («Migraciones de la base de datos»). Un dial
nuevo del código que aún no está en el documento usa su default hasta la siguiente
publicación. Si la lectura de Postgres falla y este proceso no tiene una lectura
anterior, el worker no monta la review: el job se reencola o va a la DLQ. Sin
Postgres, en desarrollo, valen los defaults del código; en
producción el `web` y el worker no arrancan.

| Sección | Dial | De fábrica | Qué hace |
|---|---|---|---|
| Motor | `review_engine` | `llm` | `llm` (grafo de personas) o `claude` (la skill en `claude-runner`). Cada review fija motor y modelos al empezar y los conserva al reanudar o reintentar ([ADR-0042](adr/0042-motor-y-modelo-por-review.md)) |
| Motor | `llm_diff_strategy` | `entero` | `entero`: cada persona lee el diff de hoy. `auto`: el diff de la review es el efectivo y, si no cabe en un lote, se parte en grupos. Se copia al arrancar, como el motor. Con `claude` el grafo no lo lee |
| Motor | `llm_model_seams` | vacío | Modelo de la pasada de costuras. Vacío u `off` no la corre. Solo entra con `auto`, dos grupos o más y una arista entre ellos |
| Motor | `llm_model_grouper` | `deepseek-v4-flash-revisor` | Modelo que busca, antes de verificar, hallazgos repetidos lejos o en otro fichero. Vacío u `off`: solo se juntan los cercanos ([ADR-0092](adr/0092-un-agrupador-junto-a-la-cercania.md)). Puede ser el de una persona. Gasta de `verifier_budget_tokens` |
| Motor | `llm_model_<rol>` | `deepseek-v4-flash` en las personas; `glm5.3-flash` en `verifier` y en `orchestrator`; `off` en `fixer`; vacío en `seams` | Modelo de cada rol con `llm`: las personas (`correctness`, `security`, `arch` y las de `ce-code-review`), `verifier`, `fixer` y `orchestrator`. Vacío y `off` dejan el rol sin modelo; otro valor tiene que ser un modelo del registro. Una persona sin modelo no entra en el fan-out. El verificador no comparte modelo con una persona encendida y usa otra familia ([ADR-0087](adr/0087-modelos-baratos-en-todos-los-roles.md)). `llm_model_orchestrator` es un solo dial para `depth`, `intent` y `select` ([ADR-0068](adr/0068-orquestador-en-el-grafo-llm.md)): vacío u `off`, no hay llamada y el roster es el de la puerta. Un documento anterior no trae la clave y se queda vacío, sin migración. En el escritorio, sección Nodos, la ficha muestra el dial. Sin modelo, el switch queda apagado y el selector dice «Elige un modelo». El desplegable tiene una sola opción para apagar, «No corre», y guarda `off`, igual que el switch. Un vacío ya publicado se ve igual: la ficha apagada. La `0017` copió a cada dial vacío el binding que tenía el registro; la `0033` y la `0034` cambian los diales que aún traen el modelo de fábrica anterior |
| Motor | `models_registry` | la siembra de `0006` con la tabla de `0016` y los modelos de `0033`, sin `bindings` | Dial documento: proveedores y modelos («Diales documento»). El modelo de cada rol es `llm_model_<rol>`. Un documento con `bindings` responde 400 y nombra la migración `0017` y Nodos |
| Motor | `claude_model` | `deepseek-v4-flash` | Modelo del CLI con `claude`: `claude` (Anthropic) o uno de `CLUSTER_MODELS`. Vacío es `claude`. En el escritorio, en la ficha de Nodos |
| Nodos | `node_prompts` | guía leída del fichero en cada persona y en `depth`, `intent` y `select`; `system` e `instructions` de fábrica en el verificador y el corrector; `instructions` en `cli` | Dial documento ([ADR-0047](adr/0047-instrucciones-por-nodo.md), [ADR-0048](adr/0048-personas-de-ce-code-review.md), [ADR-0076](adr/0076-lo-comun-primero-y-la-guia-al-final.md)). Una persona solo tiene `guide` (no vacía, hasta 32 000 caracteres): la ficha la edita y viaja dentro de la hoja. Publicar `system`, `lens`, `instructions` o `persona` en una persona responde `400`. «Restaurar valores» copia el fichero. El verificador y el corrector tienen `system` e `instructions`; `cli`, solo `instructions`. Publicar `persona` en esos tres responde `400`. Los pasos del orquestador (`depth`, `intent`, `select`) solo tienen `guide` (no vacía, hasta 32 000 caracteres), que viaja al principio del sistema de su llamada; su fábrica es `src/agent_review/personas/<paso>.md` y su contrato de salida sigue en el código ([ADR-0080](adr/0080-guias-del-orquestador-en-el-repo.md)). La ficha no pinta esos textos: el markdown está en la ayuda, de solo lectura, y el modelo no lo recibe. El código añade el payload, el protocolo de herramientas y la guarda del CLI. Si al montar falta el rol, el lector pone la fábrica. Un documento anterior, restaurado del historial, se convierte con la regla de `0019`: la guía es la publicada si ya hay texto y, si no, el fichero |
| Claude | `claude_timeout_s` | `21600` | Segundos de pared del CLI (1–21600). No se apaga |
| Claude | `claude_max_turns` | `200` | Turnos del CLI (1–2000); 0 quita `--max-turns` y solo corta el reloj. Los dos techos valen igual con Anthropic y con el clúster; el worker los manda en cada `POST /run`. Agotarlos parkea con motivo `ceiling` y no reintenta: ese job no se suelta al subir el dial; hay que eliminarlo y volver a lanzarlo |
| Política | `max_autonomy` | `report` | Techo global de autonomía: `report` (solo informa), `fix_with_approval` (pausa y pide decisión humana) o `fix_auto` (además arregla sin preguntar lo que las reglas permitan). Es el único techo: ningún fichero ni el código lo limitan ([ADR-0046](adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md)). La migración `0003` lo sembró con el techo efectivo de entonces (`report`) |
| Política | `autonomy_policy` | el de `0005` con `default_action: escalate`, `require_verified_for: [P0, P1, P2, P3]`, `on_unverified: hold` y `degrade_to: step` ([ADR-0088](adr/0088-la-fabrica-verifica-p2-y-retiene.md)). La migración `0035` pasa a P0–P2 y `hold` una base que siga con lo sembrado, y la `0043` sube a `P3` la que siga con lo de la `0035` ([ADR-0097](adr/0097-un-fallo-dice-quien-da-la-entrada.md)) | Dial documento: reglas, gate de severidad y guardas («Diales documento») |
| Política | `scope_ignore` | vacío | Patrones extra, separados por comas, que el alcance ignora |
| Presupuesto y lotes | `llm_max_findings` | `10` | Hallazgos por persona, aplicados después de L0 (los más graves primero). La fábrica ya no anuncia el tope; si un texto publicado aún trae `{max_findings}`, se sustituye por este número |
| Presupuesto y lotes | `llm_budget_tokens_per_pr` | `2000000` | Tope de tokens **por review** de las personas y el orquestador; al agotarse, lo que falte se registra como `budget_exhausted` (§2). El fix y el verificador tienen contadores propios (`budget:fix` y `budget:verify`) |
| Presupuesto y lotes | `llm_batch_max_chars` | `20000` | Tamaño de un lote en caracteres de diff; un fichero que no cabe se trocea por hunks y solo un hunk que no cabe sale `too_large` |
| Presupuesto y lotes | `scope_moved_min_lines` | `8` | Líneas mínimas de un bloque movido al reducir el diff. La 060 se cerró sin medir tres PR; el 8 se queda |
| Presupuesto y lotes | `scope_group_max_batches` | `4` | Lotes de un grupo antes de partirlo por directorio. La 060 se cerró sin esa medida; el 4 se queda |
| Presupuesto y lotes | `scope_map_max_chars` | `8000` | Caracteres del mapa del cambio. Lo que no cabe se cede y se dice |
| Presupuesto y lotes | `large_review_max_chars` | `200000` | Por encima, el resumen propone partir el PR por los grupos. Por debajo, la review también es parcial si corta el presupuesto |
| Presupuesto y lotes | `llm_max_concurrent_calls` | `4` | Llamadas al mismo proveedor a la vez, en este proceso. Vale también con `entero` |
| Presupuesto y lotes | `llm_batch_retries` | `4` | Reintentos de un lote ante un corte del proveedor, un cierre sin contenido o sin JSON; cada reintento añade un aviso al diff del lote. El cuaderno, si lo hay, sigue detrás. Agotados, el lote sale `failed` y la review sigue |
| Presupuesto y lotes | `llm_context_max_chars` | `40000` | Tope del bloque L1 (fichero completo + `context_docs` del perfil) por lote; el diff no se recorta |
| Presupuesto y lotes | `llm_context_safety_margin` | `0.10` | Margen sobre la estimación de tokens al comprobar si el prompt cabe en la ventana declarada del modelo. 0 compara el estimado crudo. No se lee del entorno |
| Verificador | `verifier_max_concurrent` | `3` | Sitios que `verify` comprueba a la vez ([080](iniciativas/archivo/080-consumo-de-la-review/spec.md) D3). Cada llamada sigue bajo `llm_max_concurrent_calls`. Con `1`, en serie y sin hilos. El resultado sale en el orden de los sitios, no en el de llegada |
| Verificador | `verifier_max_findings` | `20` | Sitios del código que se verifican por review, los más graves primero; el resto queda `unverified` sin llamada. Un sitio son los candidatos del mismo fichero con anclas a cinco líneas o menos, más los que el agrupador cree repetidos, y entra con todos ([ADR-0089](adr/0089-el-tope-cuenta-sitios.md)), en una sola verificación ([ADR-0090](adr/0090-un-veredicto-por-defecto.md)). El orden es severidad, personas distintas del bloque de anclas cercanas, confianza y fichero/línea ([073](iniciativas/archivo/073-verificador-que-lee/spec.md) D6). Con `on_unverified: hold`, los que el tope deja fuera no se publican (decisión 6) y el resumen lo cuenta aparte |
| Verificador | `verifier_max_tool_calls`, `verifier_max_context_bytes` | `80`, `60000` | Topes del bucle *ReAct* por hallazgo |
| Verificador | `verifier_budget_tokens` | `800000` | Tope de tokens del verificador por review, en su **propio** contador (`budget:verify:<clave>`). Separado de `llm_budget_tokens_per_pr`: las personas no pueden gastarlo. Sin saldo ni para el primer turno, el hallazgo queda `unproven` sin llamar al modelo ([073](iniciativas/archivo/073-verificador-que-lee/spec.md) D1/D2) |
| Verificador | `verifier_require_verified_for` | `P0,P1,P2,P3` | Respaldo si `autonomy_policy` no declara `severity_gate.require_verified_for` |
| Bucle de lectura | `review_tools_roles` | todas las personas | Roles LLM que pueden leer ficheros y hacer `grep` mientras revisan; vacío = una llamada por lote como en 008. El resto, en «Revisor con herramientas» |
| Operación | `llm_reviewer_enabled` | `true` | Personas LLM, verificador y fixer del motor `llm`. Apagado, solo corren las deterministas. Se aplica a las reviews nuevas: un hilo que ya fijó modelos los conserva |
| Operación | `teams_enabled` | `false` | Avisos y decisiones por Teams. El worker lo lee al tomar cada job |
| Operación | `sandbox_enabled` | `false` | Verificar los parches en el `sandbox-runner`. Apagado, un fix queda `NOT_VERIFIABLE`. Una wave ya encolada termina; la siguiente no se produce |
| Operación | `fix_delivery` | `diff` | Entrega de un parche verificado: `diff` o `suggestion` (si el VCS la pinta) |
| Operación | `max_fix_lines` | `30` | Líneas que puede tocar como mucho un parche del fixer |
| Operación | `fixer_window_lines` | `400` | Líneas del fichero, numeradas, que recibe el fixer alrededor de la línea del hallazgo (tope de 60 000 caracteres en la ventana entera: si no cabe, se cortan solo las líneas más largas; índice de símbolos si el fichero no cabe). Un rango fuera de la ventana o que toque una línea cortada no se propone ([048](iniciativas/archivo/048-lente-sobre-el-cambio-entero/spec.md) D7) |
| Operación | `max_fix_attempts_job` | `3` | Intentos de verificar una wave ante un fallo transitorio del sandbox antes de su DLQ. Viaja dentro del job (`FixJob.max_attempts`): el `fix-worker` no lee Postgres |
| Operación | `max_review_attempts` | `3` | Intentos de una review ante un fallo transitorio antes de la DLQ |
| Operación | `decision_ttl_s` | `604800` (7 días) | Espera de una decisión humana; pasada, se publica sin decisión. Cuenta para las pausas que empiezan después de publicarlo |
| Operación | `checkpoint_retention_days` | `30` | Días que se guardan el hilo y el histórico de una review terminada. Un hilo en pausa humana no se poda |
| Operación | `node_retry_max_attempts`, `node_retry_initial_interval_s`, `node_retry_backoff_factor`, `node_retry_max_interval_s` | `3`, `0.5`, `2.0`, `8.0` | Reintento de un paso del grafo sin sacar el job de la cola; `1` intento lo desactiva |
| Operación | `repo_profile` | el de `0007` | Dial documento: el perfil del repo («Diales documento») |
| Analista | `analyst_model` | vacío | Modelo del CLI de Claude en una sesión del analista ([090](iniciativas/archivo/090-analista-desde-el-escritorio/spec.md)). Vacío: el del CLI. No es el de las reviews ni el del grafo que mide |
| Analista | `analyst_max_calls` | `1000` | Llamadas al modelo del grafo que puede gastar una sesión, de 1 a 5000. Con *k* = 3 y los siete casos, el examen de una persona son de 48 a 210; el del verificador, hasta unas 2160: con la fábrica solo cabe en una selección de casos. Los diales viajan dentro de la sesión: publicar otros no cambia la que ya empezó |
| Analista | `analyst_timeout_s` | `7200` (2 h) | Tiempo que puede trabajar Claude, de 300 a 21600 s |
| Analista | `analyst_judge_max_calls` | `5000` | Llamadas que puede gastar el `juez` en medir la propuesta de una sesión, de 1 a 20000. Va aparte de `analyst_max_calls`. Con *k* = 3, los siete casos vistos son unas 2520 (la mitad si la referencia ya está medida; publicar un ajuste que lee el grafo obliga a repetirla) y cinco apartados, unas 1800 más. Un grupo que no cabe no se empieza |
| Analista | `analyst_daily_max_calls` | `7000` | Llamadas que suman las sesiones creadas en el mismo día UTC, con las de su `juez`, de 1 a 50000. A una sesión nueva le toca lo que queda, y a su `juez`, lo que queda tras ella |
| Analista | `analyst_autonomy` | `propone` | Qué se aplica sin una persona cuando el `juez` confirma la mejora: `propone` (nada), `aplica` (publica los ajustes) o `aplica-todo` (además, *auto-merge* del PR). La sesión lleva el nivel con el que salió y al acabar vale el más bajo de ese y el publicado. Lo que exige está en el [ADR-0084](adr/0084-el-analista-en-su-contenedor.md) |
| Analista | `analyst_launch` | `mano` | Cuándo sale una sesión sola: `mano` (nunca), `empeora` (la última medición del grafo, de menos de 24 h, empeora en más casos de los que mejora), `noche` o `empeora-y-noche`. Publicarlo autoriza el gasto. Solo sale si en el tope del día cabe una sesión entera con su `juez` |
| Analista | `analyst_launch_hour` | `2` | Hora UTC de la sesión de cada noche, de 0 a 23. Con el servicio parado a esa hora, sale hasta seis horas después |
| Trazas | `langsmith_enabled` | `false` | Envía la traza de cada review a LangSmith ([079](iniciativas/archivo/079-trazas-en-langsmith/spec.md)). Interruptor de integración: solo se enciende con `LANGSMITH_API_KEY`. El worker lo lee al tomar cada job |
| Trazas | `langsmith_project` | `agent-review` | Proyecto de LangSmith. Se crea solo con la primera traza |
| Trazas | `langsmith_endpoint` | `https://eu.api.smith.langchain.com` | API de la región de la organización (la UE). La clave solo vale en la suya. Solo acepta la API `https` de LangSmith (`api.smith.langchain.com` o `*.api.smith.langchain.com`) sin usuario ni puerto: otro valor, vacío incluido, responde `400` al publicar |
| Trazas | `langsmith_payloads` | `completo` | `completo`: prompts, respuestas y estado recortado, con los secretos tapados. `metadatos`: solo árbol, tiempos y tokens |
| Trazas | `langsmith_project_url` | vacío | URL del proyecto en la interfaz de LangSmith, copiada tras la primera traza. La ficha enlaza a `<URL>/t/<hilo>`, sin la consulta ni el fragmento de lo copiado; el hilo es la `review_key` con `~` en vez de `/`, porque LangSmith no abre un hilo con `/`, y solo con `langsmith_enabled` encendido. Vacía: la ficha no enlaza. Una URL que no es `http(s)` con host responde `400` al publicar |

El rol `operador` publica en `/config` o en el escritorio. El `lector` ve la pantalla y
no guarda. Cada control nace con el valor **publicado**. **Restaurar** lo devuelve a
ese valor y **Valor de fábrica** (escritorio) pone el default del código; ninguno de
los dos escribe. **Guardar** publica el formulario entero, con todos los diales, en
`panel_config` y su historial.

Ningún dial queda bloqueado por el despliegue
([ADR-0045](adr/0045-lo-publicado-manda-en-cada-tramo.md)). Lo publicado se aplica a
la siguiente review y también al siguiente tramo de las que están aparcadas, en pausa
o en reintento. La excepción es el motor y los modelos de una review ya empezada: se
quedan los suyos, y su ficha lo avisa («Relanza para cambiar»).

Los diales de «Operación» se leen de lo publicado al tomar cada job (el grafo, los
intentos, la entrega y el canal de Teams) y en cada ciclo de poda (la retención):
cambiarlos no reinicia nada. En el escritorio no comparten sección: los avisos de
Teams están en Despliegue → Teams, la verificación de parches en Despliegue →
Sandbox y los revisores con modelo en Revisión → Motor; los intentos de una
revisión, la espera de una decisión, la caducidad de una cancelación y la
retención, en Revisión → Vida de una revisión; el reintento de un paso y el de un
lote, en Grafo → Reintentos; el formato, el tamaño, las comprobaciones y el
cierre de un parche, en Grafo → Parches. El escritorio no tiene sección Operación.

Los cuatro **interruptores** (`teams_enabled`, `sandbox_enabled`,
`llm_reviewer_enabled` y `langsmith_enabled`) solo se pueden encender si el despliegue tiene la
integración. El worker anuncia en `reviews:worker:engines` (`integrations`) qué le
falta para cada una: las variables de §3 sin valor o, para el LLM, las referencias
`${VAR}` del registro sin resolver. Encender una integración con algo en esa lista, o
sin anuncio del worker en los últimos 180 s, responde `400` con el campo. Apagarla
siempre se puede. El contrato de arranque de cada integración está en §3.

Los valores con los
que se pintó el formulario viajan con él: si lo publicado cambió con la pantalla
abierta, o el despliegue añadió o retiró un dial, el guardado responde `409`.

Secretos, URLs, puertos y binarios no están en la pantalla: siguen en el entorno
([ADR-0013](adr/0013-secretos-por-entorno-fail-closed.md)).

### Diales documento (040, 041)

Cuatro diales tienen por valor un objeto, no un escalar (`DocumentDial`,
[ADR-0046](adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md),
[ADR-0047](adr/0047-instrucciones-por-nodo.md)). Se publican en `POST /config` como texto YAML o como
objeto; el servidor los valida con el mismo cargador que usa el worker y guarda el
objeto. Uno inválido responde `400` con el campo y, si el YAML no parsea, la línea.
`autonomy_policy` y `repo_profile` se editan como YAML en el escritorio
(`YamlField`) y en la pantalla `/config` (`DialControl`). `models_registry` se
edita en el escritorio, sección Registro de modelos, con un formulario: una
ficha por proveedor y una por modelo. En `/config` sigue el YAML de los diales
documento. El mensaje
del `400`, con la línea, se pinta bajo el campo del dial; el escritorio lleva
además a su sección.
`node_prompts` se edita en el escritorio, sección Nodos: la guía en las
personas. El verificador, el corrector y `cli` no tienen editor de texto: su
`system` e `instructions` siguen en el documento y el modelo los recibe, y el
markdown del rol está en la ayuda, de solo lectura. `depth`, `intent` y `select`
tampoco tienen ficha: su `guide` se edita en el JSON del dial. La guía de fábrica es el
fichero de `references/personas/` o, en `arch` y en los pasos del orquestador,
`src/agent_review/personas/<rol>.md`.
«Restaurar valores» lo vuelve a leer. Los otros tres diales documento se
sembraron en `0005`–`0007` copiando el fichero de `config/` del 2026-12-05, y
`0008` copió el texto que había en los adaptadores.

- **`autonomy_policy`** («Política»): la política
  ([ADR-0003](adr/0003-autonomia-como-politica-por-hallazgo.md)): `default_action`,
  `severity_gate`, `rules` en orden (gana la primera que casa) y `guards`. Claves
  válidas en `when`: `protected_subject`, `severity`, `autofix_class`, `confidence` y
  `paths`; una desconocida se rechaza al publicar, igual que un
  `guards.max_inline_comments` que no sea un entero no negativo (lo leen los dos
  motores, 076). No lleva `max_autonomy`, que es su
  propio dial: publicarla con él responde `400`. El bloque `severity_gate`
  ([ADR-0024](adr/0024-gate-de-severidad-en-la-politica.md), extendido por
  [ADR-0074](adr/0074-el-gate-deja-en-hold-lo-que-no-se-pudo-verificar.md)) es el
  umbral compartido con L2 (`require_verified_for`, de fábrica `[P0, P1, P2, P3]`) y la
  política de publicación: un hallazgo del umbral sin veredicto positivo se degrada
  con `on_unverified: degrade` (lo que hace el motor si falta la clave) o se esconde
  con `on_unverified: hold`, el de fábrica —queda en `merged`,
  no se publica ni entra en `fix_dispatch`—; un `refuted` con `on_refuted: drop` no
  se publica (sigue en `merged` para la métrica). `degrade_to` acepta `P0`…`P3` o
  `step` (el de fábrica): un escalón abajo. Con `hold`, lo que el verificador no
  pudo leer (presupuesto o fallo) se publica igualmente degradado, y el resumen lo
  cuenta. Lo mismo si se quedó sin veredicto. Lo que el tope dejó fuera se esconde, con su
  propio motivo y su línea en el resumen: si aparece, sube `verifier_max_findings`. Sin
  verificador solo se rebajan los `P0` y `P1`
  ([ADR-0088](adr/0088-la-fabrica-verifica-p2-y-retiene.md)).
  También se publica degradado lo que confirmó sin escribir el escenario de tres
  partes ([ADR-0089](adr/0089-el-tope-cuenta-sitios.md)), y un `P0` o un tema protegido que
  leyó y no pudo ni probar ni descartar
  ([ADR-0093](adr/0093-el-verificador-ve-el-cambio-entero.md)). Lo que el verificador confirma
  pero no es un fallo (mantenimiento, intencionado, anterior al PR o que nadie puede provocar) no se publica con
  ningún valor de `on_unverified`: queda en la ficha con la regla `gate:impact`, y la
  cabecera del comentario lo cuenta como «solo en la ficha»
  ([ADR-0091](adr/0091-verdad-y-consecuencia.md)).
- **`models_registry`** («Registro de modelos» en el escritorio; en `/config`, el YAML): el registro de modelos
  ([ADR-0015](adr/0015-registro-declarativo-de-modelos.md),
  [ADR-0061](adr/0061-un-solo-sitio-por-modelo.md)). Declara proveedores y
  modelos, con sus capacidades. El modelo de cada rol (`correctness`,
  `security`, `arch`, `fixer`, `verifier`) es el dial `llm_model_<rol>`, no una
  clave de este documento. Un documento que aún traiga `bindings` no carga: el
  mensaje nombra la migración `0017` y Nodos.

  Las claves **no** van en el registro: `api_key` es vacía o una referencia
  `${VAR}` a un campo `Secret` de origen `tercero` de `Settings`. Un literal o una
  referencia a otro campo responden `400`. Si la variable tiene valor no lo puede
  comprobar el `web`, que no ve los secretos: lo comprueban el arranque del worker
  (§3) y su anuncio de integraciones. Para añadir un proveedor con su propia clave,
  se añade el campo a `Settings` y se referencia desde el registro; el test
  `tests/test_live_models.py` (`-m live`) comprueba contra la API que las capacidades
  declaradas (`json_mode`, contexto) se cumplen. No hay registro implícito: sin
  registro no hay modelos.

  El worker tiene un único `RegistryProvider`, que rehace el registro cuando cambia
  el documento publicado o un dial de rol: cambiar de modelo o de proveedor no
  reinicia nada. Al arrancar contrasta los modelos que nombran los diales con
  `GET /models` del proveedor. Sin ninguno, no sondea y lo dice. Un modelo que
  el proveedor no lista, o que el dial nombra y el registro no tiene, falla el
  arranque. Una credencial rechazada (401/403) o un proveedor que no responde
  solo dejan un aviso: el worker sirve también al motor `claude`, y una clave
  del LLM caducada no debe pararlo entero
  ([037](iniciativas/archivo/037-arranque-en-una-orden/spec.md)). Un registro
  publicado después no se contrasta con el proveedor.
- **`repo_profile`** («Operación»): el perfil del repo: identidad, imagen del CI y su
  digest, `setup`, `checks`, orden de `verify`, `scope`, `context_docs`,
  `context_denylist` y `expected_tools`. `scope.surfaces` (rol → lista de globs)
  amplía los patrones con los que la puerta de entrada admite a una persona; no
  sustituye los de fábrica ni enciende a una persona sin modelo
  ([048](iniciativas/archivo/048-lente-sobre-el-cambio-entero/spec.md) D2). Al publicar se rechaza cualquier problema de
  contrato (`profile.parse_profile`); al montar una review, un perfil que no sea un
  mapa deja la review sin perfil y lo avisa. Sus `setup` y `checks` corren en el
  sandbox: publicarlo da la misma capacidad que antes daba editar el fichero. El
  `sandbox-runner` y el `fix-worker` no leen Postgres: el worker sella el perfil en
  cada wave (`FixJob.profile`), el `fix-worker` lo reenvía en `POST /verify` y el
  lector de contexto manda el `context_denylist` en `POST /workspaces`.

### Migraciones de la base de datos

`web` y `worker` aplican al arrancar las migraciones pendientes de
`agent_review.migrations` y anotan cada una en `schema_migrations`. Corren en una
transacción con un cerrojo consultivo, así que los dos pueden arrancar a la vez.
`0011` es la excepción de orden: la imagen anterior rechaza la clave `persona`
dentro de cada rol (`clave desconocida persona`, y en `cli` «no tiene sistema»).
Hay que parar el `web` y el `worker` de esa imagen antes de arrancar esta, y
levantarlos juntos. Un worker que siga vivo después de la migración no monta la
review y, al tercer intento, la manda a la cola de fallos. El escritorio de este
corte se publica a la vez: uno anterior reenvía `node_prompts` sin `persona` y el
`POST` responde 400, sin guardar. `make reset` conserva `schema_migrations` junto
con las tablas de diales, así que no deshace la `0011` ni quita la clave.
`0015` tiene la misma regla: la imagen anterior rechaza la clave `lens` y la nueva
rechaza `persona` en una persona. Se paran el `web` y el `worker` de la anterior
antes de arrancar esta, y el escritorio se publica a la vez.
`0019` también: la imagen anterior rechaza `guide` y esta rechaza `system`,
`lens`, `instructions` o `persona` en una persona, y `persona` en el verificador,
el corrector y `cli`. Se paran el `web` y el `worker` de la anterior antes de
arrancar esta, y el escritorio se publica a la vez. Un escritorio anterior, que
reenvía la lente o el documento, recibe 400.

| Versión | Nombre | Qué hace |
|---|---|---|
| 1 | `esquema_de_diales` | Crea `panel_config` y `panel_config_history` si no existen |
| 2 | `diales_iniciales` | Escribe una revisión nueva (actor `migracion-0002`) con el documento completo: lo publicado y, si no, los valores del `.env` del 2026-12-04 (`review_engine=claude`, `review_tools_roles=correctness`; el resto, los de fábrica) |
| 3 | `max_autonomy` | Revisión nueva (`migracion-0003`) con `max_autonomy` = el techo efectivo de entonces, el menor entre el `max_autonomy` de `config/autonomy.yaml` y el dial retirado `max_autonomy_override`, que en desarrollo daba `report`. Quita `max_autonomy_override` del documento |
| 4 | `diales_de_operacion` | Revisión nueva (`migracion-0004`) con los diales de «Operación» de `secrets/dev.env` del 2026-12-05: los de fábrica salvo `llm_reviewer_enabled=true`. Uno ya publicado conserva su valor |
| 5 | `politica_de_autonomia` | Revisión nueva (`migracion-0005`) con `autonomy_policy` = `config/autonomy.yaml` de ese día sin `max_autonomy`, si no estaba ya publicado |
| 6 | `registro_de_modelos` | Igual (`migracion-0006`) con `models_registry` = `config/models.yaml` |
| 7 | `perfil_del_repo` | Igual (`migracion-0007`) con `repo_profile` = `config/repo_profile.emotivoo-v2.yaml` |
| 8 | `instrucciones_por_nodo` | Igual (`migracion-0008`) con `node_prompts` = el sistema y el prefijo que tenían los adaptadores el 2026-12-05, escritos en el módulo y no leídos del código vivo ([ADR-0047](adr/0047-instrucciones-por-nodo.md)) |
| 9 | `personas_de_ce_code_review` | Revisión nueva (`migracion-0009`) que sustituye el sistema compartido de las personas por el texto de cada rol, si nadie lo editó, y añade los diales de modelo que `0002` no conocía ([ADR-0048](adr/0048-personas-de-ce-code-review.md)) |
| 10 | `conservar_claves_ausentes` | Disparador `BEFORE UPDATE`: un documento que no trae una clave conserva la que ya estaba ([ADR-0049](adr/0049-lo-publicado-no-redirige-un-secreto.md)). Si un POST viejo ya borró los diales documento, restaurar la fila de historial del actor `migracion-0008` (o una posterior que aún los tenga) y borrar las revisiones de `panel_config_history` posteriores |
| 11 | `persona_en_la_ficha` | Revisión nueva (`migracion-0011`) que añade `persona` a cada rol de `node_prompts` con el markdown de fábrica, si esa clave falta o está vacía. No toca `system` ni `instructions` ([ADR-0050](adr/0050-la-ficha-edita-la-persona.md)). A diferencia de `0005`–`0009`, lee los ficheros que siguen en el repo: los de la skill y `src/agent_review/personas/`. La imagen anterior no puede seguir en marcha cuando se escribe: rechaza la clave. Un documento de antes de esta migración sigue montándose en esta imagen, porque el lector rellena `persona` desde el fichero |
| 15 | `lente_de_cada_persona` | Revisión nueva (`migracion-0015`) que, en cada persona, saca la lente de `instructions` a `lens` si `instructions` termina con el contrato de fábrica, cambia la lente de fábrica de `0009` por la de `reviewer_prompts` y quita `persona`. Si `instructions` no termina con el contrato, `lens` toma la fábrica, `instructions` se conserva y lo deja en el log. Una `persona` editada no pasa a lente: queda en el historial. Añade `fixer_window_lines` = 400 ([ADR-0055](adr/0055-la-ficha-edita-la-lente.md)) |
| 18 | `instrucciones_sin_tope` | Revisión nueva (`migracion-0018`) que sustituye `instructions` de una persona solo cuando son idénticas a la fábrica anterior (la que termina en `Como maximo {max_findings} hallazgos.`) por la fábrica sin tope. Un texto editado se conserva. Hace `setdefault` de `review_tools_notebook_chars` = 4000, `review_tools_diff_page_chars` = 8000, `review_tools_diff_pages_per_batch` = 1 y `review_tools_diff_pages_per_review` = 4. Los números están escritos en la migración, no leídos de `Settings` |
| 19 | `guia_de_cada_persona` | Revisión nueva (`migracion-0019`) que, en cada persona, deja solo `guide` con el fichero y quita `system`, `lens` e `instructions`. Si alguno no era el de fábrica, lo deja en el log: dejan de viajar. Quita `persona` del verificador, el corrector y `cli`. El documento anterior queda en el historial. La misma función convierte un documento restaurado después ([ADR-0076](adr/0076-lo-comun-primero-y-la-guia-al-final.md)). La imagen anterior no puede seguir en marcha cuando se escribe: rechaza `guide` |
| 20 | `dial_del_orquestador` | Revisión nueva (`migracion-0020`) que hace `setdefault` de `llm_model_orchestrator` = `""`. Un valor ya publicado no se pisa. Vacío es no llamar al modelo ([ADR-0068](adr/0068-orquestador-en-el-grafo-llm.md)) |
| 21 | `resultados_de_grupo` | Crea `group_reviews`: el resultado de un par persona × grupo, con la clave de la [060](iniciativas/archivo/060-revision-por-grupos/spec.md) D10. No toca el documento de diales |
| 22 | `diales_de_grupos` | Revisión nueva (`migracion-0022`) que hace `setdefault` de `llm_diff_strategy` = `entero` y del resto de diales del reparto con su fábrica. Un valor ya publicado no se pisa |
| 23 | `corridas_del_gold_set` | Crea `eval_runs` y `eval_run_cases`: cada corrida del gold set y sus celdas caso × configuración ([069](iniciativas/archivo/069-corridas-del-gold-set/spec.md)). Borrar una corrida borra sus celdas. No toca el documento de diales |
| 24 | `presupuesto_del_verificador` | Revisión nueva (`migracion-0024`) que hace `setdefault` de `verifier_budget_tokens` = `800000` ([073](iniciativas/archivo/073-verificador-que-lee/spec.md) D1). No pisa un valor publicado |
| 25 | `trazas_en_langsmith` | Revisión nueva (`migracion-0025`) que hace `setdefault` de los cinco diales de LangSmith, apagados (`langsmith_enabled` = `false`, región UE) ([079](iniciativas/archivo/079-trazas-en-langsmith/spec.md)). No pisa un valor publicado |
| 26 | `verificador_en_paralelo` | Revisión nueva (`migracion-0026`) que hace `setdefault` de `verifier_max_concurrent` = `3` ([080](iniciativas/archivo/080-consumo-de-la-review/spec.md) D3). No pisa un valor publicado |
| 27 | `grabaciones_candidatas` | Crea `eval_recordings`: las grabaciones del gold set hechas desde el escritorio, con su caso, huella, configuración, modelo, corrida y `promoted_at` ([083](iniciativas/archivo/083-gold-set-desde-el-escritorio/spec.md) D4). No toca el documento de diales |
| 28 | `guias_del_orquestador` | Revisión nueva (`migracion-0028`) que añade a `node_prompts` la `guide` de `depth`, `intent` y `select` con su fichero de fábrica (`src/agent_review/personas/<paso>.md`), si el paso falta o su guía está vacía. No toca lo publicado ni el resto del documento; sin `node_prompts` publicado no escribe nada ([ADR-0080](adr/0080-guias-del-orquestador-en-el-repo.md)) |
| 29 | `casos_apartados` | Crea `eval_heldout_cases`: los casos apartados del gold set, una fila por nombre y versión con el caso entero en `jsonb` ([088](iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md) D7 y D11). No toca el documento de diales |
| 30 | `motivo_del_veredicto` | Añade a `eval_run_cases` el motivo del veredicto de cada celda ([ADR-0083](adr/0083-un-repetido-no-es-un-falso.md)). No toca el documento de diales |
| 31 | `sesiones_del_analista` | Crea `analyst_sessions`: las sesiones del analista, con su petición, gasto, rama, informe y PR. Un índice impide dos abiertas a la vez ([090](iniciativas/archivo/090-analista-desde-el-escritorio/spec.md)). Los diales `analyst_*` no se siembran: mientras nadie los publique, vale la fábrica del código |
| 32 | `juez_del_analista` | Añade a `analyst_sessions` el veredicto y las llamadas del `juez`, y crea `analyst_judgements` (el encargo y su respuesta) y `analyst_factory_passes` (las pasadas de referencia ya pagadas) |
| 33 | `diales_de_modelo_actualizados` | Revisión nueva (`migracion-0033`) que añade a `models_registry` los modelos `qwen4-max` y `glm5.4` si faltan, y a `glm5.3-flash` su `json_mode` y su suelo de razonamiento si no los declara. Después pasa a `qwen4-max` las personas de razonamiento, a `glm5.4` el verificador y a `glm5.3-flash` el orquestador, solo si guardan su valor de fábrica anterior. No enciende un rol vacío ni pisa una ficha. Si un cambio dejaría el registro sin cargar, o al verificador con el modelo de una persona, no lo hace y lo deja en el log ([ADR-0085](adr/0085-modelos-por-nodo.md)) |
| 34 | `modelos_baratos_hasta_medir` | Revisión nueva (`migracion-0034`) que pasa a `deepseek-v4-flash` las siete personas que siguen en `qwen4-max` y a `glm5.3-flash` el verificador que sigue en `glm5.4`. Mismas salvaguardas que la `0033`. No toca el registro ni el orquestador ([ADR-0087](adr/0087-modelos-baratos-en-todos-los-roles.md)) |
| 35 | `gate_verifica_p2_y_retiene` | Revisión nueva (`migracion-0035`): el gate pide veredicto también a los `P2` y retiene lo no confirmado, y el tope `verifier_max_findings` pasa de 5 a 20, solo en las claves que sigan con lo sembrado ([ADR-0088](adr/0088-la-fabrica-verifica-p2-y-retiene.md)) |
| 36 | `un_veredicto_por_defecto` | Revisión nueva (`migracion-0036`): el contrato del verificador responde `defects`. Conserva el texto editado ([ADR-0090](adr/0090-un-veredicto-por-defecto.md)) |
| 37 | `impacto_del_defecto` | Revisión nueva (`migracion-0037`): cada defecto confirmado lleva `impact`. Conserva el texto editado ([ADR-0091](adr/0091-verdad-y-consecuencia.md)) |
| 38 | `agrupador_de_repetidos` | Revisión nueva (`migracion-0038`): `llm_model_grouper` = `deepseek-v4-flash-revisor`, u `off` si el registro publicado no lo declara. No pisa un valor publicado. Cambia la primera frase del contrato del verificador si sigue como la dejó la `0036` ([ADR-0092](adr/0092-un-agrupador-junto-a-la-cercania.md)) |
| 39 | `el_verificador_ve_el_cambio` | Revisión nueva (`migracion-0039`): el contrato del verificador dice que la causa puede estar en otro fichero del PR. Conserva el texto editado ([ADR-0093](adr/0093-el-verificador-ve-el-cambio-entero.md)) |
| 40 | `lo_que_aplica_el_analista` | Añade a `analyst_sessions` lo que la sesión aplicó sin una persona, qué lo impidió y cómo se deshizo. No toca el documento de diales |
| 41 | `veredicto_sobre_lo_publicado` | En los veredictos guardados del `juez` (`analyst_sessions` y `analyst_judgements`), el lado de referencia pasa de `factory` a `current`. No toca el documento de diales |

`0002`–`0009` llevan sus valores escritos en `agent_review.migrations`: al migrar, los
ficheros y las variables de las que salieron ya no existen. `0011`, `0019` y `0028`
leen el fichero que sigue en el repo: la guía de fábrica es ese markdown.

### Revisor con herramientas (023)

El *prompt* del bucle anuncia **siempre** todas las capacidades del puerto (modos,
`ref`, `files_only`, `depth`): esos diales deciden el coste y la forma de servir,
nunca la disponibilidad. `read_diff` no es del puerto: el sistema lo anuncia solo si
el rol tiene herramientas y el cupo por lote es mayor que 0. Con todos en su valor
de fábrica, todas las personas leen con `grep` en `regex`, índice de símbolos, bloque
de lecturas y caché de E/S. Son de la sección «Bucle de lectura».

| Dial | De fábrica | Qué hace | Apagado ⇒ qué pasa |
|---|---|---|---|
| `review_tools_max_turns` | `40` | turnos con herramientas por lote (sin contar el final forzado) | — |
| `review_tools_max_calls` | `8` | total de peticiones por lote | — |
| `review_tools_max_bytes` | `60000` | bytes servidos por lote | — |
| `review_tools_calls_per_turn` | `3` | peticiones atendidas en un mismo turno | se sube junto con `review_tools_max_calls`: con más por turno y el mismo total, el lote se agota antes |
| `review_tools_grep_mode` | `regex` | modo por defecto de `grep` (`literal` \| `regex`) | el adaptador sirve literal aunque el *prompt* anuncie `regex`; pedirlo explícito **sí** funciona |
| `review_tools_read_outline` | `on` | habilita `mode="outline"` en `read_file` | pedirlo cae a `full` y se avisa |
| `review_tools_read_state` | `on` | bloque de lecturas de la review en el *prompt* | no viaja el bloque; las citas se siguen validando con el registro |
| `review_tools_truncation_notice` | `on` | aviso de corte con el tamaño real del fichero | el corte se aplica igual pero **no** se anuncia: solo para reproducir el *prompt* viejo |
| `review_tools_strict_calls` | `off` | error explícito por petición no atendida | el excedente se descarta con un `AVISO` en el `<tool_result>` |
| `review_tools_precache_context` | `on` | L1 precargado en el bucle | baja el *prompt* base del lote; el modelo debe leer lo que necesite (cuesta turnos) |
| `review_tools_io_cache` | `on` | caché de E/S por review (ahorra E/S, no *prompt*) | cada lote vuelve a leer del repositorio |
| `review_tools_notebook_chars` | `4000` | caracteres del cuaderno de lotes ya cerrados, al final del mensaje desde el segundo lote. Lo reciben todas las personas | `0` no lo añade |
| `review_tools_diff_page_chars` | `8000` | caracteres de una página de `read_diff`. Un hunk que no cabe se corta y la línea incompleta no se sirve | una página que no cabe no se sirve |
| `review_tools_diff_pages_per_batch` | `1` | páginas de `read_diff` que un lote puede servir. Un intento del lote que falla devuelve lo que gastó y el reintento vuelve a recibir el cuerpo | `0` no anuncia la herramienta |
| `review_tools_diff_pages_per_review` | `4` | páginas de `read_diff` que una persona puede servir en toda la revisión | al llegar, la siguiente página responde que el cupo de la review está agotado |

Desde 023, todos estos diales **actúan**: el modo de `grep` y las peticiones por turno
fijan defaults, `review_tools_strict_calls` cambia el descarte por un error explícito, y
los de lectura, corte, precarga y caché cambian lo servido o el *prompt* con el sentido
de la tabla. Con `review_tools_grep_mode=literal` un `mode="regex"` explícito del
modelo se atiende igual; el dial solo fija el default. Ninguno cambia lo
que el *prompt* anuncia de `read_file`, `grep` y `list_dir`. `list_dir` dice que
`glob` y `depth` equivalen a `Glob`. `git_blame`, `git_log` y `git_show` no son
un dial: el protocolo las nombra solo si el lector anuncia `git.blame`,
`git.log` y `git.show` (el del runner). La vista de la ficha las incluye si
hay `SANDBOX_RUNNER_URL`. Sin runner no se anuncian. `read_diff` es aparte: el
sistema lo anuncia solo si el rol tiene herramientas y `review_tools_diff_pages_per_batch`
es mayor que 0. No lee el repositorio, no suma `tool_calls` ni `bytes_served` y sí ocupa
un hueco de `review_tools_calls_per_turn`. `make eval TOOLS=1` activa el rol `correctness` con
`--tools`, sin tocar lo publicado.

**Para activar la Fase 3** hacen falta las cinco cosas:

1. `max_autonomy` ≥ `fix_with_approval`.
2. `llm_reviewer_enabled` encendido y un modelo para los roles `correctness` y
   `fixer` en `models_registry`.
3. `sandbox_enabled` encendido, con `SANDBOX_RUNNER_URL` y los secretos del sandbox.
4. `ci_image_digest: sha256:…` en el perfil (`repo_profile`).
5. Haber cerrado P6.

Si falta cualquiera, el fix queda `NOT_VERIFIABLE`.

---

## 3. Secretos

Principio: la aplicación solo lee variables de entorno, y en producción no arranca
si falta un secreto obligatorio ([ADR-0013](adr/0013-secretos-por-entorno-fail-closed.md)).
Vacío y `change-me` (el placeholder histórico de la plantilla) son igual de «falta»
(`settings.is_missing`).

**Las integraciones se exigen por presencia, no por su interruptor**
([ADR-0046](adr/0046-la-configuracion-de-despliegue-pasa-a-diales.md)). Teams, el
sandbox y el LLM se encienden con un dial (§2), que cambia sin reiniciar, así que el
arranque no lo mira. Una integración está **presente** si el entorno declara alguno de
sus secretos de terceros (para el LLM, alguna de las variables que referencia el
registro de modelos). Presente, el arranque exige todos sus secretos (*fail-closed* a
medias); ausente, no exige ninguno y la integración no se puede encender. Un valor de
ejemplo (`change-me`) cuenta como declarado, para que producción lo rechace en vez de
arrancar sin la integración (`settings.integration_present`).

### 3.1 Dónde viven: `secrets/dev.env`, cifrado

`secrets/<entorno>.env` sigue siendo el inventario versionado y cifrado
([ADR-0039](adr/0039-secretos-versionados-con-sops.md)): los valores secretos van
en `ENC[...]` y el resto se lee en el diff. Lo que arranca el perfil `stack` es
`data/stack.env`, que no se versiona
([ADR-0056](adr/0056-el-escritorio-arranca-el-resto.md)). La primera vez que ese
fichero no existe, `make up` importa de aquí lo que pueda descifrar. Lo único que
queda fuera del repo, además de `data/`, es la llave privada de age.

```bash
make env            # descifra secrets/dev.env -> .env (0600, atomico)
make env-edit       # edita el cifrado: descifra en memoria, $EDITOR, recifra y valida
make env-check      # invariantes; NO necesita la llave (corre en make ci)
make env-reencrypt  # recifra con el encrypted_regex de .sops.yaml (tras ampliarlo)
```

- **Los secretos del perfil no se quedan en `.env`.** `make up` conserva la
  contraseña de Postgres que ya había (en `.env` o, si ahí no está, en el fichero
  cifrado) y quita de `.env` las claves que ya guarda `data/stack.env`; lo demás
  se queda. El resto del perfil se edita en Despliegue → Arranque. `make env`
  sigue descifrando el inventario a `.env`; el siguiente `make up` lo reduce otra
  vez.
- **Rotar un secreto del perfil** es guardarlo en Arranque y pulsar Arrancar el
  resto. Vale para todos, también para los bearers que genera el sistema: en blanco
  conservan el valor. Fuera quedan `POSTGRES_PASSWORD`, que además hay que cambiar
  dentro de Postgres, y las claves de las pasarelas, que se crean solas en su volumen. `make env-edit` cambia el inventario cifrado, que solo se importa si
  `data/stack.env` aún no existe.
- **`make env-edit` valida después de editar** porque `sops edit` deja en claro una
  clave nueva que no esté en el `encrypted_regex` de `.sops.yaml`; el `check` frena
  el commit en la máquina, no en el PR.
- **Añadir un secreto** es, en este orden: declararlo en `Settings` con `Secret` y su `origin`,
  añadirlo a `encrypted_regex` de `.sops.yaml`, `make env-reencrypt` y después
  `make env-edit` para darle valor. El recifrado no es opcional: `sops edit` cifra
  con el regex guardado **en el fichero**, no con el de `.sops.yaml`, y sin él la
  clave nueva se escribiría en claro. `make env-check` falla si el regex del fichero
  y el de `.sops.yaml` no coinciden, y `make env-edit` se niega a abrir el editor.
  Si falta el paso del regex, el CI lo nombra (`scripts/env.py check`).
- **Todo `secrets/*.env` tiene entrada en `config/envs.yaml`**: `make env-check`
  rechaza un fichero sin registrar, que de otro modo nadie comprobaría.
- **`DATABASE_URL` va cifrada** aunque no sea `Secret`: lleva la contraseña de
  Postgres. Dentro de los contenedores la construye `docker-compose.yml` desde
  `POSTGRES_PASSWORD`.
- **Los comentarios no se cifran**: `make env-check` rechaza un secreto con valor
  en una línea comentada (`# CLAVE=valor`); vacío (`# CLAVE=`) se admite.
- **Compartir un secreto con otra máquina** sigue siendo `make env-edit` en el
  inventario cifrado. Cada host genera sus bearers internos la primera vez que
  crea `data/stack.env`.
- **La llave** vive en `~/.config/sops/age/keys.txt` (ruta por defecto de sops:
  no hay que exportar nada; `$XDG_CONFIG_HOME/sops/age/keys.txt` si esa variable
  está definida) o donde diga `SOPS_AGE_KEY_FILE`. En CI, sin fichero:
  `SOPS_AGE_KEY` con la llave o `SOPS_AGE_KEY_CMD` con el comando que la imprime. Se pide o se genera
  la tuya (ver [`secrets/README.md`](../secrets/README.md)); sin copia offline,
  perderla obliga a rotar todos los secretos.

Dependencias: `sops` y `age`, binarios estáticos. Sin privilegios, en `~/.local/bin`:

```bash
curl -sSL -o ~/.local/bin/sops https://github.com/getsops/sops/releases/download/v3.11.0/sops-v3.11.0.linux.amd64
curl -sSL https://github.com/FiloSottile/age/releases/download/v1.2.1/age-v1.2.1-linux-amd64.tar.gz | tar xz -C /tmp
cp /tmp/age/age /tmp/age/age-keygen ~/.local/bin/
chmod +x ~/.local/bin/sops ~/.local/bin/age ~/.local/bin/age-keygen
```

**El contrato se declara en el modelo, no en una lista**
([ADR-0022](adr/0022-contrato-de-secretos-declarado.md), iniciativa 020): cada campo
secreto de `Settings` lleva un descriptor `Secret` en su `metadata` que dice de
dónde viene el valor (`origin`, obligatorio: `tercero` si lo emite otro sistema, como
el VCS, el LLM, Teams o el registro; `interno` si lo comparten nuestros servicios),
en qué procesos aplica, qué condición lo activa y qué se espera del valor; el
contrato se deriva con `settings.secrets_for(settings, proceso)`. Las claves cifradas
que no son campos (`SECRETOS_EXTRA` de `scripts/env.py`) declaran el mismo origen:
`POSTGRES_PASSWORD` es interna y `NAN_API_KEY`, de tercero. Añadir un campo secreto y
olvidar su comprobación deja de ser posible, y el valor de ejemplo se declara una sola
vez: API, web y el `sandbox-runner` comparten el predicado `settings.is_missing`, que
encapsula la lista `settings.PLACEHOLDER_VALUES`.

| Variable | Qué es | Obligatoria | Dueño |
|---|---|---|---|
| `TWG_BBC_TOKEN` (+ `TWG_SITE`, `TWG_USER`) | API token *scoped* del **actor de servicio** de Bitbucket (lectura y escritura de PRs) | Con `twg` | Agente |
| `GITHUB_TOKEN` | PAT *fine-grained*: `pull_requests: write` + `contents: read` | Con `github` | Agente |
| `TOOLING_WEBHOOK_SECRET` | HMAC-SHA256 del `POST /webhook/tooling` | Siempre en producción | Agente **y** CI |
| `REVIEWS_DECISION_TOKEN` | Bearer del canal de decisión: quien lo tiene decide | Siempre en producción | Agente |
| `TEAMS_NOTICES_KEY` | Cola outbox de avisos al canal (`reviews:notices`); no es un secreto | Si Teams está presente | Agente |
| `TEAMS_BOT_ID` / `_TENANT_ID` / `_TOKEN` | Identidad y secreto del bot (Teams App / Azure Bot). Los lee **solo** `teams-bot` | Si Teams está presente, en producción | Agente |
| `TEAMS_BOT_SHARED_SECRET` | Bearer del `/healthz` del bot (ingress interno) | Si Teams está presente, en producción | Agente |
| `LLM_API_KEY` | Clave del proveedor LLM. Es la única referencia que `api_key` del registro puede usar (`${LLM_API_KEY}`). `${GITHUB_TOKEN}` y el resto de secretos de tercero se rechazan al publicar ([ADR-0049](adr/0049-lo-publicado-no-redirige-un-secreto.md)) | Si el registro la referencia y el LLM está presente | Agente |
| `SANDBOX_RUNNER_TOKEN` | Bearer compartido entre el `fix-worker` y el runner | Si el sandbox está presente; siempre para el `fix-worker` y el runner en producción | Agente |
| `SANDBOX_CONSOLE_TOKEN` | Bearer de **solo lectura** de la consola del runner: lo usa el `web` y solo abre `GET /verify/{run_key}/console`, no `POST /verify` | Para la consola en vivo del panel | Agente |
| `SANDBOX_GIT_TOKEN` | Token de **solo lectura** del VCS para clonar en el runner (workspace de lectura y clon del fix). El host lo elige `VCS_PROVIDER`: `github.com` o `bitbucket.org`. Vacío, el clon es anónimo: vale para un repo público. No se cae a `GITHUB_TOKEN` ni a `TWG_BBC_TOKEN`, que publican | Si el sandbox está presente | Agente |
| `CLAUDE_RUNNER_TOKEN` | Bearer entre el worker y `claude-runner` | Siempre en el worker y en `claude-runner`: el worker monta los dos motores ([036](iniciativas/archivo/036-motor-elegido-desde-el-panel/spec.md) D3). `make up` lo genera | Agente |
| `CLAUDE_CHECK_TOKEN` | Bearer de **solo** `POST /session/check` de `claude-runner`: lo usa el `web` para probar un token de Claude antes de guardarlo. No abre `POST /run` | Siempre en producción, en `web` y `claude-runner` | Agente |
| `NAN_API_KEY` | Clave de `api.nan.builders` para `nan-gateway`. Vacía: ese proceso usa `LLM_API_KEY`. No entra en el runner. La API, el worker y el sandbox la reciben vacía aunque esté en el `.env` | No, si `LLM_API_KEY` ya está | Agente |
| `LANGSMITH_API_KEY` | Clave de LangSmith (región UE) de tipo «Tracing Only»: es de la organización y solo escribe trazas; no sirve para leerlas. La lee el worker si `langsmith_enabled` está encendido ([079](iniciativas/archivo/079-trazas-en-langsmith/spec.md)). `make status` la prueba con un lote vacío contra las dos regiones (`422` es aceptada) y dice en cuál vale. El worker la recibe de `data/stack.env` («Clave de LangSmith» en Despliegue → Arranque); Compose la deja vacía en `api` y `sandbox-runner`. `make up` solo la importa de `secrets/dev.env` cuando crea ese fichero: si ya existía, se pone en Arranque y se vuelve a crear el worker. Caduca al año: se crea otra en Settings → API Keys de LangSmith, se cambia con `make env-edit` y en Arranque | Con `langsmith_enabled` | Agente |
| `ANALYST_GITHUB_TOKEN` | PAT *fine-grained* de **este** repo, no del que se revisa: `contents: write` + `pull_requests: write`. Con él el analista sube su rama y abre el PR ([ADR-0084](adr/0084-el-analista-en-su-contenedor.md)). Solo lo recibe el proceso de `analista`; Claude no lo ve, y Compose lo deja vacío en el resto | No. Sin él, la sesión acaba `fallida` antes de gastar y dice que falta | Agente |
| `CLAUDE_GATEWAY_TOKEN` | Override del `master_key` de `nan-gateway`. Vacío: `claude-runner` lee el fichero que crea `nan-gateway-token` (`CLAUDE_GATEWAY_TOKEN_FILE`). No es la clave del clúster. El hijo lo recibe como `ANTHROPIC_AUTH_TOKEN` solo cuando el destino es el clúster | No | Agente |
| `CLAUDE_GIT_TOKEN` | Override de solo lectura para el checkout. Vacío: el runner reutiliza `GITHUB_TOKEN` o `TWG_BBC_TOKEN` ([ADR-0032](adr/0032-clonado-claude-con-el-token-de-vcs.md)). El subproceso `claude` no lo hereda | No, si el token de VCS ya está | Agente |
| `SANDBOX_REGISTRY_HOST` / `_USER` / `_TOKEN` | `pull` de la imagen del CI. El token solo se envía a `SANDBOX_REGISTRY_HOST` (en este despliegue, `crg.apkg.io`). Otro host en `ci_image` falla el pull sin login | Para verificar | Infra |
| `TWG_TOKEN` | API token de Atlassian para `twg jira` | Fase 4 | Agente |
| `POSTGRES_PASSWORD` | Credencial de Postgres | En producción | Infra |

La sesión de Claude no es una variable de entorno. El panel la escribe en
`CLAUDE_SESSION_PATH` con modo `0600` y `claude-runner` la lee para
`GET /session` y para inyectarla al subproceso. El worker no monta el volumen.
No caduca por tiempo ([037](iniciativas/archivo/037-arranque-en-una-orden/spec.md) D7):
el panel la prueba con una llamada real antes de guardarla y rechaza un token que
no funciona. El escritorio, en Despliegue → Credenciales, usa el mismo `POST`. Los avisos
apuntan a `panel_public_url`, que es esa interfaz.
`GET /api/claude/session` dice si el fichero sigue y no devuelve el token; a un operador le da sus cuatro últimos caracteres (`tail`), igual que `GET /api/credentials/twg`. Si una review falla sin motivo clasificado, el runner repite esa
prueba; si el token ya no vale, retira el fichero y el job se aparca como
`session`. Con el sistema levantado, también se escribe y se prueba desde la
terminal, con el token por stdin:

```bash
docker compose exec -T claude-runner python -m agent_review.claude_session check  # el guardado
docker compose exec -T claude-runner python -m agent_review.claude_session write  # guarda el de stdin
```
El modelo del CLI es el dial `claude_model` de `/config` (`claude`,
`deepseek-v4-flash` o `glm5.3-flash`). El worker lo manda en cada `POST /run` y
pregunta `GET /session?model=` por ese mismo modelo; sin `model`, el runner usa
`claude` (Anthropic). El `backend.json` que guardaba `/claude`
antes de [036](iniciativas/archivo/036-motor-elegido-desde-el-panel/spec.md) se borra al
arrancar el `web`. Con un modelo del clúster el diff deja de ir a Anthropic y va a `api.nan.builders`
a través de `nan-gateway`. La clave del clúster no entra en el runner. La API,
el worker y el sandbox cargan el `.env` entero y la dejan vacía, así que tampoco
la ven. El egress del gateway no abre otro destino: un sidecar con
`NET_ADMIN` solo deja salir a `api.nan.builders`, y LiteLLM no tiene ese
privilegio. El `master_key` de esa pasarela lo crea `nan-gateway-token` la primera
vez, en el volumen `gateway_token`, con modo `0600`: lo leen root en el gateway y
en el runner, no el hijo del CLI. La jaula tampoco puede leer ese fichero, y su
valor se redacta de la salida también cuando el destino es Anthropic. No es una variable del `.env`. Borrar el
volumen lo rota.
El aviso de Teams lleva el enlace al panel y no el token. Al guardarla, los
jobs parqueados por falta de sesión vuelven a `reviews:jobs`; los del cupo se
quedan, porque soltarlos volvería a gastarlo.

El `fix-worker` tiene su propio contrato, mucho menor: en producción solo exige
`SANDBOX_RUNNER_URL` y un `SANDBOX_RUNNER_TOKEN` real, porque no recibe ningún otro
secreto (compose le pasa las variables una a una, sin `env_file`).

Reglas de higiene:

- `.env` con permisos `600`, fuera de git y de la imagen.
- Los secretos se copian a otra máquina por un canal seguro, nunca por el repo ni
  por chat.
- Los logs nunca muestran valores.

### Rotación

| Secreto | Cadencia | Procedimiento |
|---|---|---|
| `TWG_BBC_TOKEN` | 90 días o ante sospecha | Desde el escritorio, Despliegue → Credenciales: se prueba y la siguiente llamada lo usa. El fichero gana al entorno mientras exista. «Volver al del arranque» lo borra. `make env-edit` cambia el arranque, no ese fichero |
| `TOOLING_WEBHOOK_SECRET` | 90 días | **A la vez** en el agente y en la variable *secured* del CI |
| `SANDBOX_RUNNER_TOKEN` | 90 días | Nuevo valor en Despliegue → Arranque y **Arrancar el resto** (recrea los dos) |
| `SANDBOX_CONSOLE_TOKEN` | 90 días o ante sospecha | Nuevo valor en Despliegue → Arranque y **Arrancar el resto** (recrea el runner; `web` relee el fichero) |
| `CLAUDE_CHECK_TOKEN` | 90 días o ante sospecha | Nuevo valor en Despliegue → Arranque y **Arrancar el resto** (recrea el runner; `web` relee el fichero) |
| `SANDBOX_GIT_TOKEN` | 90 días o ante sospecha | Nuevo token de solo lectura → runner |
| `REVIEWS_DECISION_TOKEN` | 90 días o al salir alguien con acceso | Nuevo valor → `api` → avisar a quien decide |
| `TEAMS_NOTICES_KEY` | — (no es un secreto: es una clave de cola) | Cambiarla requiere reiniciar worker y bot a la vez |
| `TEAMS_BOT_TOKEN` / `_SHARED_SECRET` | 90 días o ante sospecha | Nuevo valor en Despliegue → Arranque y **Arrancar el resto** (recrea `teams-bot`) |
| `LLM_API_KEY` | Según el proveedor | Rotar en el proveedor |
| `NAN_API_KEY` | Según el clúster | `scripts/up.py credenciales` la pide si el clúster la rechaza (o `make env-edit`) → `docker compose up -d nan-gateway`. `api`, `worker` y `sandbox-runner` la pisan a vacío: cargan el `.env` entero y, si no, verían la clave |
| `ANALYST_GITHUB_TOKEN` | 90 días o ante sospecha | Nuevo token en Despliegue → Arranque y **Arrancar el resto** (recrea `analista`). Con una sesión en marcha, espera a que acabe: recrearlo la deja `fallida` |
| `POSTGRES_PASSWORD` | 180 días | `ALTER ROLE` + secreto + recrear los contenedores |

---

## 4. Contrato con el CI del repo revisado

Es la única pieza que vive fuera de este repo y es **opcional**
([ADR-0004](adr/0004-ingesta-diferida-por-artefacto-del-ci.md)). Sin ella, cada review
sale degradada por TTL. El paso de PHPStan del CI hace:

```bash
# El cuerpo se construye UNA vez: la firma es sobre los bytes exactos que se envían.
jq -n \
  --arg repo "$BITBUCKET_REPO_FULL_NAME" \
  --argjson pr_id "$BITBUCKET_PR_ID" \
  --arg head_sha "$BITBUCKET_COMMIT" \
  --arg pipeline_id "$BITBUCKET_BUILD_NUMBER" \
  --arg payload "$(cat var/tooling/report.json)" \
  '{repo: $repo, pr_id: $pr_id, head_sha: $head_sha, pipeline_id: $pipeline_id,
    tool: "phpstan", payload: $payload}' > /tmp/agent-body.json

SIGNATURE=$(openssl dgst -sha256 -hmac "$TOOLING_WEBHOOK_SECRET" -r /tmp/agent-body.json | cut -d' ' -f1)

curl -sS -X POST "$REVIEWS_URL/webhook/tooling" \
  -H "Content-Type: application/json" \
  -H "X-Reviews-Signature: $SIGNATURE" \
  --data-binary @/tmp/agent-body.json || true
```

| Campo | Regla |
|---|---|
| `repo` | `workspace/repo`. Debe coincidir con el configurado; si no, `400` |
| `pr_id` | `BITBUCKET_PR_ID`. No existe en builds de rama; sin él, `400` |
| `head_sha` | `BITBUCKET_COMMIT` |
| `base_sha` | *(Opcional.)* SHA de la base del PR. Si falta, el worker lo pide al VCS al consumir el job (008) |
| `pipeline_id` | `BITBUCKET_BUILD_NUMBER`: distingue una re-ejecución del mismo commit |
| `tool` | Una de las `expected_tools` del perfil |
| `payload` | Salida **cruda** de la herramienta, como string |
| Firma | HMAC-SHA256 del cuerpo crudo en `X-Reviews-Signature` |
| Fallo | `\|\| true`: el agente caído no puede poner rojo el pipeline |

---

## 5. API y CLI

| Método | Ruta | Auth | Respuestas |
|---|---|---|---|
| `GET` | `/healthz` | — | `200` |
| `POST` | `/webhook/tooling` | HMAC | `202 aceptado` (encolada), `202 pendiente` (faltan artefactos), `200 duplicado`, `400`, `401`, `413` |
| `GET` | `/pending` | — | Lista la ingesta vencida (`expired`) o ya degradada (`degraded`), sin aplicar el TTL. Quien degrada y encola es el barrido del worker |
| `GET` | `/reviews/paused` | — | Inbox. Cada entrada trae `kind`: `human` (`state=PAUSED`, `pending`, `command_hint`) o `fix` (`state=VERIFYING`, `jobs`) |
| `GET` | `/reviews/{review_key}` | — | La misma forma que una entrada del inbox, o `404` si no consta pausada (la API no consulta el checkpointer) |
| `POST` | `/reviews/{review_key}/decision` | Bearer | `202`; `400` si el JSON o un item no es válido; `409` si no está pausada, si la pausa es de fix o si la decisión no cubre exactamente los pendientes |
| `GET` | `/profile/{repo}` | — | `{"exists", "profile"}`: el perfil publicado (dial `repo_profile`), para depurar. Ignora `{repo}`; `404` si el perfil publicado está vacío o no es un mapa |

Cuerpo de una decisión:
`{"actor": "ana", "items": [{"finding_id": "…", "outcome": "approved|rejected|noted|dropped", "note": ""}]}`.
En la pausa del motor `llm` valen `approved`, `rejected` y `noted`. En la de
publicación (`pause_kind=publication`) valen `approved` (publicar) y `dropped`
(no publicar).

```bash
agent_review list                                       # reviews pausadas y orden sugerida
agent_review decide '<review_key>' --actor ana \
  --approve <id> --reject <id> --note "falso positivo" --noted <id>
agent_review decide '<review_key>' --actor ana --drop <id>   # pausa de publicación
```

La `review_key` lleva `/` y `:` (`cqm/emotivoo-v2:430:<sha>:<pipeline>`): ponla entre
comillas. Exit `1` = no está pausada; exit `2` = decisión rechazada (falta algún
pendiente, un id es ajeno, se usó `expired` o el resultado no vale en esa pausa).

Una grabación hecha desde el escritorio es una candidata en Postgres
(`eval_recordings`). Para que entre en el repositorio, el operador la hace
oficial desde la pantalla de la candidata (`POST /api/eval/candidates/{id}/promote`
con `confirm: true`): `web` escribe el fichero y `stack-status` commitea ese
solo path. Desde la consola, con el stack en marcha, `make eval-promover`
escribe y no commitea:

```bash
make eval-promover CANDIDATA=gr-1a2b3c4d   # escribe la candidata en su caso
git diff tests/eval/gold/                  # y se revisa antes del commit
```

Postgres no publica puerto, así que la orden corre en un contenedor de un solo
uso de `eval-worker` (`docker compose run --no-deps`), en la red del stack y con
tu usuario y tu grupo. Monta `tests/eval/gold` con escritura en
`/promover/gold`, y `src` y `scripts` del árbol de trabajo en solo lectura
encima de los de la imagen. Escribe el `recorded*.json` del caso y marca la
candidata como promovida. Sin `CANDIDATA`, sale `2` sin lanzar el contenedor.
Fuera de compose, con una base accesible por `DATABASE_URL`, es
`uv run --extra dev python scripts/eval.py promover --candidata <id>`. Sale `2` con el motivo, sin escribir nada, en cinco casos: la base
no responde, la candidata no existe o ya se promovió, el caso no está, su
huella ya no casa con el caso, o la medida es inválida (no se puede reproducir;
una que solo suspende una compuerta sí entra, [ADR-0086](adr/0086-solo-se-hace-oficial-lo-medible.md)). El push de la rama es `GET`/`POST /api/eval/push`
(el POST pide `confirm: true`): `stack-status` usa el agente SSH del host, sin
`--force`. Sin agente, o si la rama va por detrás, se niega
([ADR-0082](adr/0082-hacer-oficial-desde-el-escritorio.md)). `stack-status` monta
el socket que decía `SSH_AUTH_SOCK` al crearlo. Si el agente cambia (otra sesión,
un reinicio) o el contenedor se creó sin él, hay que recrearlo desde una terminal
que lo tenga: `docker compose up -d --force-recreate stack-status`. El resto de
`make eval` está en [desarrollo §1](desarrollo.md#evaluación-de-la-review-gold-set).

El **maestro** ([088](iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md) D8)
compara los hallazgos de una review `claude` y una `llm` del mismo PR y commit,
con el stack en marcha:

```bash
make eval-maestro REPO=acme/tienda PR=42                 # último commit con las dos
make eval-maestro REPO=acme/tienda PR=42 COMMIT=1a2b3c   # un commit (SHA o prefijo)
make eval-maestro REPO=acme/tienda PR=42 JSON=1          # salida en JSON
```

Elige las dos reviews en el historial (`reviews:history`): sin `COMMIT`, la
`claude` más reciente que tenga una `llm` del mismo commit, y de cada motor la
más reciente. Para fijar una ejecución concreta,
`scripts/eval.py maestro --claude '<review_key>' --llm '<review_key>'`. Lee los
hallazgos del último checkpoint de cada hilo (o de su `:partial`): `merged` sin
los que la política marcó `drop`. No llama al modelo ni al VCS, y no escribe
nada. La salida lista las **pistas**, **defectos que el llm no vio** y **ruido
que publicó el llm**, y las parejas; con `JSON=1`, el mismo contenido en JSON
(`claude`, `llm`, `parejas`, `pistas` con `tipo` `no_visto` o `ruido`). Corre en
un contenedor de un solo uso de `eval-worker`, en la red del stack, con `src` y
`scripts` del árbol de trabajo en solo lectura; fuera de compose, con Redis y
Postgres accesibles por `REDIS_URL` y `DATABASE_URL`, es
`uv run --extra dev python scripts/eval.py maestro --repo <repo> --pr <n>`. Sin
`REPO` o sin `PR` sale `2` sin lanzar el contenedor. Sale `2` con el motivo si
Redis o Postgres no responden, si falta la review de uno de los dos motores, si
no hay ninguna pareja del mismo commit, o si el hilo de una ya se podó por
retención.

La grabación completa
([088](iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md)) también deja una
candidata, así que corre igual, en un contenedor de un solo uso de
`eval-worker` con `src` y `scripts` del árbol de trabajo encima (el gold set ya
lo monta el servicio) y su `LLM_API_KEY`:

```bash
make eval-completa CASE=s-reembolso   # un caso; sin CASE, todo el gold set
make eval-promover CANDIDATA=gr-…     # la escribe como recorded_completa.json (sin commit)
make eval-barrido CASE=s-reembolso    # replay sin red: tabla de variantes
make eval-examen NODO=verifier CANDIDATA=<nombre> CASE=s-reembolso  # gasta: un nodo en vivo
```

Antes de la primera llamada avisa del mínimo de llamadas y de las personas que
entran; el verificador va aparte, una llamada por hallazgo candidato y sin
tope. Dentro corre `scripts/eval.py record --config completa --sink candidate`.
`--sink candidate` vale para cualquier grabación desde la consola cuando la base
responde por `DATABASE_URL`.

El **barrido** ([088](iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md) AF17,
[ADR-0081](adr/0081-barrido-y-examen-del-grafo.md)) no llama al modelo:
`make eval-barrido` (o `CASE=s-reembolso`) corre en local sobre
`recorded_completa.json` y escribe la tabla de calidad y coste. Cada celda es
recall/precision/trampas en `merged`, `policy` y publicado, con llamadas, tokens
e inline. Debajo, el recall único y el coste de cada persona de la grabación
completa. Un caso sin esa grabación sale inválido con `sin completa`, y uno cuya
grabación tiene un hallazgo que el verificador no juzgó, con ese motivo. Sale `2`
si el caso pedido no se puede medir.

El **examen** ([088](iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md) AF20)
sí llama al modelo, solo en el nodo pedido: `make eval-examen NODO=verifier
CANDIDATA=<nombre> CASE=s-reembolso`. `NODO` es una persona, `orchestrator`,
`verifier` o `seams`. `CANDIDATA` es el nombre o la ruta de un YAML de
`tests/eval/candidatas/` que cambie ese nodo. `K` (3 por defecto) es el número
de pasadas de fábrica y de candidata. Avisa antes por stderr. Una diferencia
menor que la variación entre pasadas de la fábrica sale `no concluyente`; un
rol con menos de 5 etiquetas, `muestra insuficiente`. Escribe cada caso al
terminarlo y, al final, el `conjunto`, que suma los casos medidos: ese es el
veredicto. El coste sale en dos líneas, lo pagado en vivo y la review entera. Si
el proveedor falla en el nodo, el caso sale inválido y no se pagan las pasadas que
quedan. Sale `2` si falta `NODO` o `CANDIDATA`, si la candidata no vale (se dice
antes de gastar) o si ningún caso se puede medir.

Un **caso apartado** ([088](iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md)
D7 y D11) se carga en Postgres (`eval_heldout_cases`) desde un directorio de
fuera del repo, con el stack en marcha:

```bash
make eval-apartar CASO=/ruta/fuera/del/repo/x-nuevo   # guarda el caso; otra vez, sube la versión
make eval-apartados                                  # mide vistos y apartados; solo agregados
```

El directorio es un caso como los de `tests/eval/gold/` (`labels.yaml`,
`diff.patch`, `fixtures/base` y `fixtures/head`, y sus grabaciones si las trae),
y el nombre es el `case` de `labels.yaml`. Antes de lanzar nada, sale `2` sin
`CASO`, si el directorio no existe o si está dentro del árbol de trabajo o del
repo principal (los worktrees viven dentro de él). Corre en un contenedor de un
solo uso de `eval-worker`, en la red del stack, con tu usuario y tu grupo, el
caso montado en solo lectura en `/apartar/<dir>`, y `src` y `scripts` del árbol
de trabajo en solo lectura. Valida el caso con el cargador del harness y lo
guarda entero con la versión siguiente de ese nombre. Solo imprime nombre,
versión, número de ficheros y tamaño, y no escribe nada en el repo. Sale `2`
con el motivo, sin guardar nada, si la base no responde, si el harness no carga
el caso, si el nombre no es letras, cifras, «-» o «_», si se llama como un caso
del gold set o trae su mismo `diff.patch`
(estaría en el historial de git), si contiene un enlace o si pasa de 8 MB. Fuera
de compose, con Postgres accesible por `DATABASE_URL`, es
`uv run --extra dev python scripts/eval.py apartar --caso <dir>`.

`make eval-apartados` monta el árbol de trabajo en solo lectura, materializa
los apartados fuera del repo, mide en *replay* el grafo de producción y escribe
recall, encontrados, trampas, llamadas y tokens de los vistos y de los
apartados, más el veredicto (el peor de los dos). El veredicto usa las mismas
compuertas que `make eval STRICT=1`: un P0 perdido, una trampa o un P0/P1 falso
sin anotar, o un lote sin revisar. No nombra casos, etiquetas ni hallazgos, y
el log del grafo se calla mientras mide los apartados.
Sale `2` si no hay apartados, la base no responde o la medida no se puede
completar.

El analista (Claude Code) no lee los apartados: `.claude/settings.json`, versionado,
deniega las órdenes `Bash` que nombran la tabla (`*eval_heldout_cases*`: `psql`,
`docker compose exec postgres psql …`), los volcados de la base (`*pg_dump*`, que
también cubre `pg_dumpall`), las lecturas del almacén desde la consola
(`*agent_review.eval_heldout*`, `*PostgresHeldoutStore*`, `*try_heldout*`) y la
carga, que es trabajo de una persona (`make eval-apartar*`, `*eval.py apartar*`).
Evita que los vea por accidente y deja rastro si los busca; una orden que esquive
esos textos no la para, y la revisión humana del PR sigue siendo la última barrera
(D11). Una persona en su terminal no tiene esas reglas.

### Panel de operación (`web`)

El panel es un proceso aparte (`python -m agent_review.web.main`), el servicio
`web` de Compose. Lee el estado operativo de Redis y el recorrido del
checkpointer con un pool de **solo lectura**; no recibe credencial de VCS ni clave
del LLM (solo lee estado y encola comandos). La ficha de cada review pinta, a la
derecha del grafo, el gasto en tokens, el inicio, la URL del PR, la rama, la
duración y las cifras (lecturas, hallazgos por destino, reintentos). El total de hallazgos
se reparte en publicados, fuera del cupo, retenidos, refutados, ciertos pero no un fallo, sin
ancla, no elegidos y pendientes ([098](iniciativas/archivo/098-anclar-unir-y-despues-descartar/spec.md)
D12); antes de la política solo sale el total. Con un nodo elegido,
solo lo de ese nodo y el texto de su salida. El grafo es el que guardó `scope`
(`graph_shape` en el recorrido); un nodo que no se llamó se ve apagado. En cada nodo que corrió, el tiempo va
arriba a la izquierda y, abajo a la derecha, los tokens y la caché. El panel
derecho añade la caché, los cortes de stream, los recortes de salida, los
descartes por contrato y por L0, los ficheros del diff y el tamaño de lote. No
enseña las instrucciones de las personas. El **Diario** lista cada nodo al
entrar, con su salida, su duración y sus tokens, y detrás el motivo que quedó
en el estado (una fuente estática ausente, ficheros sin revisar, o que Claude
no dejó hallazgos y por eso no se escribió en el pull request) y las líneas que
el worker anota en `reviews:journal:<review_key>`. **Razonamiento** enseña el
histórico; con un nodo elegido, solo el de ese nodo. No es el log del contenedor. Con
el motor `claude` la ficha no pinta el grafo de personas: muestra los
pasos de ese motor y, en **Claude**, cuándo arrancó el CLI, cuánto lleva y las
líneas de lo que va haciendo (herramientas y texto). Esa sección está también
mientras el CLI corre y el grafo aún no ha empezado: el apartado Log solo
tiene la nota del worker. En ese tramo la review sale de la cola y entra en
**En vuelo** como «CLI de Claude», con enlace a esa ficha. El runner las escribe en el volumen `claude_session`. Recibe el nombre del repo, sin el
token, para no lanzar la URL de otro repositorio
([ADR-0029](adr/0029-lanzamiento-desde-el-panel.md)). La sesión va en la cabecera
`X-Panel-Session` (el id de la sesión, el que dejan el login y los tests) o en la cookie
`panel_session` (el navegador no puede mandar cabeceras en una navegación normal);
**no** es `REVIEWS_DECISION_TOKEN` ni una contraseña.

| Método | Ruta | Auth | Respuestas |
|---|---|---|---|
| `GET` | `/healthz` | — | `200` |
| `GET` | `/api/setup` | — | `{"required": true}` si no hay usuarios. Público |
| `POST` | `/api/setup` | — | Alta del primer operador (043): `{"username", "password"}`. `201` con la identidad y la cookie. `409` si ya hay alguien. `400` si el nombre o la clave no cumplen |
| `GET` | `/api/session` | Sesión | Quién ha entrado y su rol: `{"user", "role"}`. `401` sin sesión. El escritorio no puede leer la cookie (`HttpOnly`) y pregunta aquí: es la única fuente del rol en el cliente |
| `POST` | `/api/session` | — | Entra (043): `{"username", "password"}`. `200` con la identidad y `Set-Cookie: panel_session=…; HttpOnly; SameSite=Lax; Max-Age=604800; Path=/` (`Secure` si el dial publicado `panel_public_url` es https). `401` igual si el usuario no existe o la clave está mal. `400` si falta un campo. Ni la contraseña ni el id vuelven en el cuerpo |
| `POST` | `/api/users` | `operador` | Crea otra cuenta: `{"username", "password", "role"}`. `201 {"user", "role"}`. `409` si el nombre existe. `403` el lector. No hay pantalla |
| `DELETE` | `/api/session` | — | Sale: `204`, borra la fila y la cookie. Idempotente |
| `GET` | `/api/state` | Sesión | Estado operativo: cola (`reviews:jobs`), en vuelo (`reviews:active:*`), pausas por `kind`, descartes (`reviews:jobs:dead`) y presupuesto (`budget:*`). Cada fila de review lleva `engine` y `models` (036): los que el worker guardó al montarla; en cola o aparcada sin montar, el motor que fijó el panel al lanzarla y `models` vacío |
| `GET` | `/api/trace/{review_key}` | Sesión | Recorrido de la review (nodos, orden real y `next`); `404` si no existe |
| `GET` | `/api/reviews/{review_key}` | Sesión | Ficha agregada de una review (029, P8): `{review_key, trace, paused, in_dead, tracked, notes[], journal[], console_available, reasoning_available, engine, models, claude, running[], launch, langsmith_url}`. `engine` y `models` son los de esa review (036): los de su hilo, si no los que guardó el worker al montarla y, sin rastro de ninguno, el motor publicado con `models` vacío. `models` va por rol (`cli` con el motor `claude`); `null` es un rol sin modelo. `running` son los nodos que el worker tiene en curso (`reviews:active`: `started_at` y ramas); vacío si no está ejecutando nada, también en una pausa. `in_dead` es true si la review está en la DLQ y false en cola, en curso o en cualquier otro sitio. `tracked` es true si sigue en cola, en curso, aparcada o en pausa. `launch` es el documento del primer tramo (`{revision, at, actor, overrides}`) o `null` si el worker aún no lo fijó o esa revisión ya no está en el historial. `trace` añade, cuando el hilo los tiene, `started_at`, `pr_url`, `source_branch`, `tokens`, `token_limit`, `findings`, `retries`, `reads` y `shape`, y en cada nodo `entered_at` (cuándo corrió), `closed_at` (cuándo se aplicaron sus escrituras; `null` en curso, en pausa o fallido), `waited`, `writes`, `tokens`, `readings`, `output` y `output_truncated`. Cada persona de `reviewers` trae además `declined`, `duration_s`, `findings_capped` y `notes` (075). Un hilo anterior los trae vacíos. `console_available` dice si hay wave de `fix` y runner configurado; `reasoning_available`, si el stream de razonamiento existe. Ninguno de los dos abre el SSE. `claude` es `{available, events_available, download_available}` si la review corre con el motor `claude` y `null` con `llm`. `langsmith_url` es el hilo de la review en LangSmith (079), con `~` en vez de `/` y compuesto con los diales publicados; sin pasada completa en el checkpointer y con la degradada, el hilo `:partial`; `null` con `langsmith_enabled` apagado o `langsmith_project_url` vacío. `404` solo si no hay traza, ni `notes`/`journal`, ni descarte en la DLQ; un descarte sin traza devuelve `200` con `trace: null` |
| `GET` | `/api/history` | Sesión | Reviews terminadas, la más reciente primero (021): resultado (completa, parcial o incompleta), hallazgos, su destino (`tally`, `null` en una entrada anterior a la 098), la severidad efectiva de los publicables (`by_severity`), tokens, ficheros revisados, si hubo razonamiento y con qué `engine` y `models` corrió (vacíos en una entrada anterior a la 036). Filtros `repo`, `pr_id` y `limit`; el escritorio los lista en Reviews |
| `GET` | `/api/reviews/{review_key}/reasoning` | Sesión | Razonamiento de los revisores por SSE (021): repite lo guardado y sigue en vivo; `404` si no hay. Con `Last-Event-ID`, reanuda tras ese evento en vez de repetirlo |
| `POST` | `/api/reviews/{review_key}/cancel` | `operador` | `200` con el efecto; `403` para `lector` o para un comando por cookie que no sea JSON del mismo origen; `409` si no aplica; `503` si Redis no responde |
| `POST` | `/api/reviews/{review_key}/retry` | `operador` | Saca el descarte de la DLQ (atómico), retira la marca de cancelación si la hay y lo reencola con `attempts=0`; `409` si no está en la DLQ (un segundo clic no encola otra copia). Si reencolar falla, el descarte vuelve a la DLQ |
| `POST` | `/api/reviews/{review_key}/forget` | `operador` | Encola el borrado local de esa ejecución ([ADR-0034](adr/0034-olvidar-una-ejecucion.md)). El worker borra el hilo, el artefacto de Claude y el estado en Redis; el panel retira la transcripción. Los comentarios del PR se quedan. Retira las copias que solo están en la cola. `409` si la clave no identifica un commit o si un worker tiene un job de esa review sin confirmar (`reviews:jobs:processing:*`; un worker muerto la retiene hasta que otro la reclame). Un lanzamiento del panel que aún no ha leído su SHA cuenta para todos los commits de su PR y pipeline. Si el job en vuelo es el propio borrado, el `409` dice que ya se está eliminando. Se mira antes de subir la generación y otra vez después de retirar la cola: si un worker la toma justo en medio, también `409`, y basta repetir cuando termine. En la ficha el botón es **Eliminar** |
| `POST` | `/api/reviews/{review_key}/relaunch` | `operador` | El mismo borrado y, cuando el worker termina, un lanzamiento nuevo con el motor publicado (`panel` o `panel-claude`). Un caso del gold set encola otro caso; si el worker ya no puede cargarlo, lo dice en el diario de la review borrada. `409` si la clave no identifica un commit, si la review está en un worker (como en `forget`) o si el caso del gold set no carga (falta un fichero, el `labels.yaml` no es YAML o algo no es UTF-8); en los tres casos no se borra nada. `503` si no se puede leer el motor. En la ficha, **Relanzar**. Mientras la review corre solo está activo **Cancelar**. En pausa salen Eliminar, Relanzar y, si la pausa sigue guardada, Cancelar, rotulado **Cancelar lo pendiente** en una pausa de fix (ya publicó) y **Cancelar la review** en una humana. Terminada o descartada, solo Eliminar y Relanzar. Si la review se pone en marcha con la confirmación abierta, confirmar no envía nada |
| `POST` | `/api/reviews/{review_key}/resume` | `operador` | Reencola la reanudación de una pausa humana resolviendo todo como `expired`; `409` si no está pausada. La UI ya **no** lo ofrece en pausas humanas: decidir es la acción (022) |
| `POST` | `/api/reviews/{review_key}/decision` | `operador` | Decisión humana explícita (022): cuerpo `{"items": [{"finding_id", "outcome", "note"}]}`. En una pausa de arreglo, `approved`/`rejected`/`noted`; en una de publicación, `approved` (publicar) y `dropped` (no publicar). La construye `build_decision` (misma que CLI/API/Teams) y la encola. El `actor` es el de la sesión. `400` cuerpo mal formado; `409` si no está pausada, no es humana, no cubre **todos** los pendientes o el resultado no vale en esa pausa; `503` si Redis no responde |
| `GET` | `/api/reviews/{review_key}/console` | Sesión | SSE de la consola del sandbox (proxy del runner); `404` si no hay verificación en curso, si el runner no tiene su buffer o si no responde (se comprueba antes de abrir el stream) |
| `POST` | `/api/launch` | `operador` | Lanza una review con la URL del pull request ([ADR-0029](adr/0029-lanzamiento-desde-el-panel.md)). Cuerpo `{"url": "https://…/pull/123"}`. `202` `{"status": "encolada", "repo", "pr_id", "pipeline_id", "engine", "actor"}`: no devuelve `review_key` porque el SHA lo lee el worker. `engine` es el motor publicado en ese momento y `pipeline_id`, `panel` con `llm` o `panel-claude` con `claude` (036 D9): el mismo commit se puede revisar con los dos motores. Los modelos no viajan: se leen al montar. `503` también si no se puede leer el motor publicado. El worker, si el orquestador está encendido, pide a GitHub los comentarios de review de ese PR; Bitbucket no los da. `400` si la URL no es un pull request de GitHub o Bitbucket, o el repo no es el del despliegue (el `VCS_PROVIDER` que anuncia el worker en marcha, o el de `data/stack.env` sin anuncio, y la identidad publicada, leídos en cada lanzamiento); `403` para `lector` o para un comando por cookie que no sea JSON del mismo origen; `503` si Redis no responde. No espera al artefacto del CI |
| `GET` | `/api/goldset` | Sesión | Casos del gold set: `{"cases": [...], "candidates_available"}`. Cada caso trae `name`, `title`, `pr_id`, `size`, `labels` (cuántas esperadas, trampas y aceptables), `fingerprint`, sus `recordings` versionadas (nombre, si la huella casa con el caso y llamadas) y sus `candidates` (sin contenido). Un caso que el harness no lee trae `error` y no tumba la lista. Sin base, `candidates_available` es falso y las listas de candidatas van vacías. Sin diff. `400` si el directorio no se puede listar. `401` sin sesión |
| `POST` | `/api/goldset/launch` | `operador` | Encola cada caso como una review del motor `llm` y abre una corrida ([ADR-0064](adr/0064-goldset-en-el-escritorio.md), [ADR-0071](adr/0071-corridas-del-gold-set.md)). Gasta tokens: sin `{"confirm": true}` en el cuerpo responde `409` `{"detail", "estimate"}` y no encola nada ([ADR-0078](adr/0078-el-gold-set-se-opera-desde-el-escritorio.md)). `202` `{"status": "encolada", "actor", "run_id", "runs": [{"case", "review_key", "repo", "pr_id"}]}`. El SHA ya va en el job, así que hay `review_key`. Cada clic es una ejecución nueva. `404` si no hay casos; `400` si uno no carga; `403` para `lector` o para un comando por cookie que no sea JSON del mismo origen; `503` si Redis no responde o no se pudo abrir la corrida |
| `POST` | `/api/eval/jobs` | `operador` | Encola una medida del gold set en `reviews:evals`, que ejecuta `eval-worker` con el mismo `run_eval()` que `make eval` ([ADR-0078](adr/0078-el-gold-set-se-opera-desde-el-escritorio.md)). Cuerpo `{"mode", "cases", "config", "tools", "verifier", "strict", "candidate", "confirm"}`. `mode` es `report` (*replay*), `live`, `record` o `banco`, y `cases` vacío es todos. `config` es lo que se mide ([088](iniciativas/archivo/088-evaluador-que-afina-el-grafo/spec.md) AF39): `grafo`, el grafo de producción con `recorded_grafo.json`, o `correctness`, un revisor con `recorded.json` o `recorded_tools.json`. Sin ella, como `make eval`: `tools` o `verifier` piden `correctness`; si no, `grafo`. `tools` y `verifier` son de `correctness`: con `grafo`, `400`. `banco` no lleva configuración (`config: grafo`, `400`). Con `correctness`, `verifier` en `report` o `record` implica `tools`, como `VERIFIER=1`. `candidate` (`gr-…`) hace el *replay* con esa candidata y solo vale con `report`; su grabación decide la configuración, y una `config` distinta es `400`, salvo una de `recorded_completa.json`, que se mide como `completa`. Lo que se graba es una candidata, nunca `recorded*.json`. Si gasta (`live`, `record`) y falta `confirm: true`, `409` `{"detail", "estimate"}`. La estimación trae `spends`, `cases`, `calls` y `at_least`, y no llama al modelo. `202` `{"job_id", "state": "en cola", "estimate"}`. `400` si un caso no existe, la combinación no vale o un campo sobra; `403` como en el lanzamiento; `503` si Redis no responde |
| `GET` | `/api/eval/jobs/{id}` | Sesión | Estado del trabajo (`ej-…`): `state` (`en cola`, `corriendo`, `hecho`, `fallido`), `progress` (caso, índice y total), `run_id`, `code`, `error` y `log` (los últimos 12 000 caracteres). Dura 7 días. La verdad de la medida es la corrida, no este estado. `404` si no está |
| `GET` | `/api/analyst/sessions` | Sesión | Las 50 últimas sesiones del analista ([090](iniciativas/archivo/090-analista-desde-el-escritorio/spec.md)): `{"sessions", "active", "nodes", "cases", "limits"}`. `active` es el id de la abierta o `null`; `nodes`, los nodos que se pueden pedir; `cases`, los casos del repo, que son los que Claude puede ver; `limits`, los diales (`judge_max_calls` es el del `juez`; `autonomy`, `launch` y `launch_hour`, los de autonomía) y las llamadas gastadas hoy (UTC), con las del `juez`. `503` si la base no responde |
| `POST` | `/api/analyst/sessions` | `operador` | Crea una sesión y la encola en `reviews:analyses`. Cuerpo `{"run_id", "node", "max_calls", "timeout_s", "confirm"}`, todo opcional: los topes solo pueden bajar los de los diales. Sin `confirm: true`, `409` con `code: "confirm"` y `estimate`. También `409` con `busy` (hay otra abierta) o `daily_limit` (tope del día gastado). `400` si el nodo o la corrida no existen, la corrida sigue abierta o no mide ningún caso del repo, o un tope se sale. `201` con la sesión; `503` sin base o sin Redis |
| `GET` | `/api/analyst/sessions/{id}` | Sesión | La sesión, con su informe (`report`). `judge_calls` es lo que lleva gastado el `juez` y `verdict`, su respuesta: `{"verdict", "reason", "seen", "held", "passes", "usage", "proposal", "deployed", "config_revision"}`, o `null`. `config_revision` es la revisión de Configuración con la que midió los dos lados. `applied` es lo que se aplicó solo, `{"level", "revision", "changed", "auto_merge", "missing", "undone"}`, o `null` con el nivel `propone`. `request.origin` dice si la lanzó una persona (`mano`) o salió sola (`noche`, `empeora`). De los apartados (`held`) solo trae la suma, que no se publica en el PR. `state` es `en cola`, `preparando`, `trabajando`, `comprobando`, `juzgando` o `publicando` y, cerrada, `hecha`, `sin mejora`, `fallida` (con `error`) o `cancelada`. `404` si no está |
| `GET` | `/api/analyst/sessions/{id}/events?after=N` | Sesión | Lo que va haciendo Claude, para sondear: `{"events", "next", "state", "closed", "usage"}`. `next` es el `after` de la siguiente petición. Se guardan los últimos 1000 pasos, 7 días |
| `POST` | `/api/analyst/sessions/{id}/cancel` | `operador` | Cancela. En cola se cierra al momento; empezada, se marca y el servicio para a Claude. Durante `publicando` ya puede haber un PR: entonces acaba `hecha`, sin aplicar nada más, y `applied.missing` lo dice. `202` con la sesión |
| `POST` | `/api/analyst/sessions/{id}/undo` | `operador` | Devuelve a su valor anterior los ajustes que publicó la sesión, en una revisión nueva, y conserva lo publicado después en otros. `409` con `code: "undo"` si no publicó nada, ya se deshizo o alguien cambió después los mismos; con `open`, si no ha terminado. `503` sin base |
| `GET` | `/api/eval/candidates/{id}` | Sesión | Una candidata (`gr-…`) frente a la grabación versionada del mismo nombre: `candidate`, `fingerprint_ok`, `versioned`, `same`, `diff` (diff unificado, como mucho 400 líneas, con `diff_truncated`) y `promote`, la orden de consola que la escribe en el caso. Añade `measurable` (`true`/`false`; `null` si el caso no está o ha caducado), `measure_error` (el motivo si es `false`), `code_matches` (si `web` lleva el código y los prompts de la rama; `null` si no se sabe, también si `stack-status` no contesta en 5 s) y `official` (la candidata que coincide con el fichero oficial: `id` y `created_at`, o `null`). `web` reproduce la candidata en la propia petición, sin guardar corrida ni llamar al modelo ([ADR-0086](adr/0086-solo-se-hace-oficial-lo-medible.md)). `404` si no está; `503` si la base no responde |
| `POST` | `/api/eval/candidates/{id}/promote` | `operador` | Hace oficial la candidata: reproduce primero la grabación en su caso con la configuración de su fichero; si la medida es inválida, `409` con el motivo sin escribir nada. Si `web` lleva otro código que la rama, la negativa añade el aviso de `make up` ([ADR-0086](adr/0086-solo-se-hace-oficial-lo-medible.md)). Si se puede medir, escribe el `recorded*.json` y pide a `stack-status` el commit de ese solo path ([ADR-0082](adr/0082-hacer-oficial-desde-el-escritorio.md)). Sin `{"confirm": true}`, `409`. `409` también si la huella no casa, ya es oficial, el gold no se puede escribir o ahora no se puede commitear. Si escribe y el commit falla, `200` con `committed: false` y `commit_error`; con `commit_unknown: true`, se cortó la espera y no se sabe si se hizo. `503` si la base falla al marcarla: el fichero vuelve a ser el de antes. Si el fichero ya estaba igual en la rama, `committed: true` con `created: false`: no hay commit nuevo y `sha` es el de `HEAD`. `403` para `lector` |
| `GET` | `/api/eval/push` | `operador` | Vista previa del push: rama, commit (`head`), remoto sin credenciales, commits por delante (si la rama aún no está en `origin`, los que no están en ninguna de las suyas), ficheros, si hay cambios sin commit y si se puede subir. `403` para `lector` |
| `POST` | `/api/eval/push` | `operador` | Sube la rama a la del mismo nombre en `origin`, sin `--force`. El cuerpo es `{"confirm": true, "branch", "head"}`, los dos de la vista previa. `409` si falta alguno, si la rama o el commit ya no son esos, si no hay agente SSH, no hay origin, la rama va por detrás o no hay nada que subir. `504` si se cortó la espera: no se sabe si se subió. `503` si `stack-status` no está. `web` espera 300 s |
| `GET` | `/api/eval-runs/{id}/compare/{otra}` | Sesión | `{"run", "baseline", "cells"}`: cada celda de la corrida frente a la de la otra con `compare()` (`case`, `config`, `recall`, `baseline_recall`, `verdict` y `reason`: sin veredicto si una de las dos no tiene medida, y `no concluyente` con su motivo si se midieron con criterios distintos). Sustituye a `EVAL_COMPARE` en el escritorio. `404` si falta una; `503` si la base no responde |
| `GET` | `/api/eval-runs` | Sesión | Mediciones (corridas), de la más reciente a la más antigua, sin los informes. Cada una trae `cases`, los nombres de sus casos, distintos y ordenados ([086](iniciativas/archivo/086-evaluaciones-en-claro/spec.md)); el escritorio arma con ellos el nombre de la línea. `503` si la base no responde |
| `GET` | `/api/eval-runs/{id}` | Sesión | La corrida con sus celdas: informe, compuertas, veredicto con su motivo (`reason`: la referencia se midió con otro criterio), atribución y recorrido acotado, y `by_role`, la suma por rol de los informes de sus celdas medidas (`eval_runs.aggregate_by_role`; vacío en una corrida anterior). `404` si no está. `503` si la base no responde |
| `GET` | `/api/help` | Sesión | Índice de la ayuda del escritorio ([084](iniciativas/archivo/084-ayuda-del-escritorio/spec.md)): `{"sections": [{"id", "title", "pages": [{"slug", "title", "kind", "order", "summary", "panel"}]}]}`, `inicio` primero. `kind` es `indice`, `glosario`, `pantalla` o `guia`; `panel` es el componente del escritorio que abre esa página. Se lee de `src/agent_review/help/` en cada petición: un texto corregido se ve sin reiniciar. `500` si una página no tiene cabecera válida |
| `GET` | `/api/help/{seccion}/{pagina}` | Sesión | Una página: lo del índice más `section` y `markdown` (sin la cabecera YAML). La sección y la página se buscan en el índice, nunca como ruta. `404` si no está |
| `GET` | `/api/help/{seccion}/terminos` | Sesión | `{"terms": {id: {"title", "short"}}}` del glosario de la sección: cada encabezado con `{#id}` y su primer párrafo. Son los tooltips del escritorio. Vacío si la sección no tiene glosario; `404` si no existe |
| `GET` | `/api/bandeja` | Sesión | Pausas humanas abiertas (sin sello): las mismas preguntas que la tarjeta de Teams. `teams_enabled` dice si Teams también las muestra. Vacío si no hay ninguna |
| `POST` | `/api/bandeja/{review_key}/decision` | `operador` | Responde una de esas preguntas. Cuerpo `{"items": [{"finding_id", "outcome", "note"}]}` o, en una pausa de publicación, `{"batch": "blockers\|all\|none"}`. `pause_id` es opcional: si viene, tiene que ser la pausa abierta de ese hilo; si ya es otra, `409` y no se responde esa. El actor es el de la sesión. Comparte el sello con Teams y con el detalle: la primera respuesta encola y el resto es `409`. `400` si el cuerpo no trae `items` ni `batch`, o trae los dos, o `pause_id` no es texto; `409` si no está pausada, no cubre los pendientes o el resultado no vale; `403` para `lector`; `503` si Redis no responde. Con Teams configurado, ganar encola `withdraw` y el bot borra la tarjeta |
| `POST` | `/api/models/catalog` | Sesión | Lo mismo que el `GET`, sobre el `models_registry` del cuerpo (`{"models_registry": {…}}`, 056). Sirve al formulario para un modelo que aún no está publicado. `400` si el cuerpo no trae un objeto o el borrador no carga. No escribe. `401` sin sesión |
| `GET` | `/api/models/catalog` | Sesión | Sugerencias de capacidades del registro publicado (054), sin escribirlo. `200` con `available`, `source`, `read_at` y `providers`: por cada proveedor, sus modelos con `model`, `api_model`, `declared` (`context_window`, `max_output_tokens`) y `catalog` (esos dos más `kind`, `reasoning` y `structured_output`) o `catalog: null` y `reason`. Empareja por `base_url` (sin barra final, host en minúsculas, sin el puerto por defecto) y, dentro, por `api_model`. Un puerto ilegible cuenta como URL desconocida y no tumba el resto del documento. Si la fuente repite una URL, se unen los modelos y, en un id repetido, se queda el primero. Con la fuente en marcha, `read_at` es la hora de la lectura (`…Z`) y la caché dura 24 h. Si models.dev no responde o no hay salida, `available: false`, `read_at: null` y cada modelo lleva `reason` «el catálogo no está disponible»; no se reintenta hasta pasados 60 s, y publicar no depende de esta llamada. Una URL que el catálogo no lista usa «el catálogo no conoce este base_url»; un modelo que no lista, «el catálogo no conoce este modelo». `kind` es informativo (`chat` si la salida incluye texto, `stt` si la entrada es solo audio, `tts` si la salida es solo audio, `null` si no encaja) y no rellena el registro. `401` sin sesión. `503` si Postgres no responde o el registro publicado no carga. `web` sale a internet por la red `reviews`; si se le corta la salida, la respuesta sigue siendo ese `200` |
| `GET` | `/api/config` | Sesión | Documento de diales vigente (027, 039): `revision`, `values` (el documento guardado, con todos los diales), `initial` (el valor publicado de cada dial; el de fábrica si falta en el documento), `factory` (el default del código; en un dial documento, lo que sembró su migración) y quién lo publicó. Los diales documento viajan como objetos. Lleva `engines`, el anuncio del worker (`reviews:worker:engines`, 036): por motor, `available`, `reason` y sus modelos (los de chat del registro con `llm`; cada modelo del CLI con su `available`, `reason` y `warning` con `claude`), y en `integrations` lo que le falta a cada interruptor (040); `null` si el worker no ha anunciado en los últimos 180 s. Lleva `startup`: por cada dial que solo cuenta al arrancar, los servicios que lo leen (053 D9); el escritorio lo usa para avisar antes de publicar. Lleva además `output_budgets`: los `max_tokens` que piden los adaptadores (`persona`, `bucle`, `verificador`, `corrector`; 056), leídos de `agent_review.output_budgets`. Y `pins: [{review_key, revision}]` con las revisiones que fijaron las reviews en curso (029, P9); el campo **se omite** si el checkpointer no respondió, para no confundir «no lo pude leer» con «ninguna review fijó revisión». `503` si Postgres no responde |
| `POST` | `/config` | `operador` | Publica el formulario entero (027, 039): cuerpo `{"revision", "values", "initial"}`, con `initial` opcional. Guarda el documento completo. Un dial documento llega como texto YAML o como objeto. `400` con `{"detail": {"field"}}` si un valor no encaja (un dial documento inválido dice el problema y, si el YAML no parsea, la línea), si se enciende una integración que el worker no anuncia completa (§2, «Diales») o si un dial de «Motor» que cambia pide algo que el worker no anuncia: el motor `claude` sin runner, un modelo del CLI sin gateway, un modelo que no está en el registro, el verificador con el modelo de una persona o todas las personas apagadas. Si cambia el modelo del CLI o el motor pasa a `llm`, lo aparcado por el destino anterior vuelve a la cola: al pasar al clúster, lo que esperaba sesión o cupo de Anthropic (`session`, `quota-wait`); al volver a `claude`, lo que esperaba al clúster (`gateway`, `cluster-wait`); al pasar a `llm`, todo eso. El job que agotó el cupo (`quota`) se queda; `409` con la revisión vigente si otro guardó antes o si `initial` ya no coincide con lo publicado; `503` si Postgres no responde |
| `POST` | `/api/config/node-prompts/{rol}/preview` | Sesión (basta el lector) | Capas que recibiría una persona con la guía del cuerpo `{"guide"}`, sin guardar nada (059, [ADR-0076](adr/0076-lo-comun-primero-y-la-guia-al-final.md)). `200` con `sections` en el orden en que viajan (normas, contrato, protocolo, contexto, material y guía): nombre, dueño, canal, caracteres y texto. Usa los diales publicados: si el rol está en `review_tools_roles`, la capa protocolo y el presupuesto del bucle son los de ese dial (topes, lecturas y `read_diff`) y el tope de hallazgos es `llm_max_findings`. El contexto y el material van con marcadores. `400` si el rol no es una persona, la guía está vacía o supera los 32 000 caracteres. `401` sin sesión. `500` si el manifiesto de `references/` no se puede ensamblar. `503` si no se puede leer lo publicado |
| `GET` | `/api/reviews/{review_key}/claude/events` | Sesión (`lector` incluido) | SSE de la conversación del CLI: lo ya escrito y cada línea nueva, hasta que la ejecución termina. Cada evento lleva `id:` (el byte donde empieza su línea) y la cabecera `Last-Event-ID` reanuda desde ahí, así que una reconexión no repite lo pintado. `404` si este commit no tiene transcripción: un `200` sin eventos hace que el navegador reintente sin fin. Cierra al llegar `finished_at` o, si el runner murió a mitad, tras 180 s sin una línea nueva. Sin sesión, `401` |
| `GET` | `/api/reviews/{review_key}/claude/download` | Sesión (`lector` incluido) | El fichero entero de esa conversación, sin corte. `404` si este commit no tiene transcripción |
| `GET` | `/api/stack/env` | Sesión | Las claves de `data/stack.env` ([ADR-0056](adr/0056-el-escritorio-arranca-el-resto.md)): `{"fields": [{name, title, help, section, generated, secret, set, value?, tail?, choices?}]}`. Dice si cada una está puesta. `tail` son los cuatro últimos caracteres de un secreto, solo para un `operador` y si tiene al menos 16. `value` solo va en las que no son secretas; a un `lector`, solo en las que tienen `choices`, y `choices` en las que tienen valores fijos (`VCS_PROVIDER`: `twg` o `github`). `section` dice si la pinta Arranque o Repositorio. `503` si `STACK_ENV_FILE` está vacío |
| `POST` | `/api/stack/env` | `operador` | Sustituye las claves que vengan: `{"values": {"CLAVE": "valor"}}` (o el mapa sin envolver). Una cadena vacía borra; los bearers internos que falten se generan. Devuelve lo mismo que el `GET`. `400` si el cuerpo no es JSON, una clave no es del fichero, un valor no es texto, tiene un salto de línea, no está en sus `choices` o es un bearer interno de menos de 16 caracteres o con alguno fuera de `A-Z a-z 0-9 . _ ~ + / = -`; en los demás, un `$` se escapa para que Compose no lo tome por una variable; `403` para `lector` o un comando que no sea JSON del mismo origen; `503` si no hay fichero o no se puede escribir |
| `POST` | `/api/stack/up` | `operador` | Pide a `stack-status` que arranque el perfil `stack` (§1). Espera a que `compose up` termine, hasta 300 s; nginx del escritorio espera 360 s en esta ruta. `200 {"started": true}`; `502` si `stack-status` no contesta o Compose falla (sin el stderr: el detalle está en el log, la fila siguiente); `409` si ya hay un arranque en curso; `403` como el anterior |
| `GET` | `/api/stack/up/log?after=N` | `operador` | Log del último arranque, escrito y redactado por `stack-status` ([ADR-0058](adr/0058-log-del-arranque.md)): `{"boot", "run", "now", "running", "next", "lines": [{seq, at, kind, text}]}`, con `kind` igual a `paso`, `salida` o `error`. `after` (0 por defecto) devuelve solo las líneas con `seq` mayor. `run` cambia con cada arranque y `seq` vuelve a 1. `boot` cambia cada vez que arranca `stack-status`, que empieza otra vez en `run` 1. `now` es la hora de `stack-status`. `403` para `lector`; `502` si `stack-status` no contesta |
| `GET` | `/api/stack/{servicio}/logs?tail=N` | `operador` | Últimas líneas del contenedor de ese servicio ([ADR-0060](adr/0060-log-de-cada-contenedor.md)): `{"service", "container", "at", "truncated", "lines": [{at, stream, text}]}`. `stream` es `stdout` o `stderr`. `at` de cada línea es la marca temporal, o `""` si no la trae (TTY o texto sin prefijo). `tail` vale 2000 por defecto y admite 1–5000; fuera de ese rango, `422`. `truncated` es cierto si faltan las primeras. El secreto se tapa salvo el tramo que cae dentro del nombre del contenedor, del servicio o del proyecto. `403` para `lector`; `404` si el servicio no está en la lista o no tiene contenedor; `502` si `stack-status` no contesta, o si no puede leer `.env` y `data/stack.env` (las dos rutas vacías, o una que no es un fichero): sin esa lista el volcado no sale. `web` espera 15 s |
| `GET` | `/api/stack/pending` | Sesión | Servidores con un reinicio pendiente ([ADR-0059](adr/0059-reinicio-pendiente-calculado.md)): `{"available", "services": [{name, action, restartable, reasons: [{kind, name}]}]}`. `kind` es `dial` (el valor publicado de un dial que ese servicio solo lee al arrancar no es el que regía cuando arrancó) o `env` (una variable de su contenedor ya no es la que daría Compose). `action` es `recreate` si hay alguna `env` y `restart` si no. `restartable` es falso para `web`. Nunca lleva un valor. Sin `stack-status`, `available: false` y la lista vacía; sin Postgres, solo cuenta `env`. Pide a `stack-status` `GET /stack/pending`, que tarda alrededor de un segundo |
| `POST` | `/api/claude/session` | `operador` | Cuerpo `{"token": "…"}`. Lo prueba con `POST /session/check` de `claude-runner` (bearer `CLAUDE_CHECK_TOKEN`): `400` con la pista del CLI si no funciona, `503` si el runner no contesta; en los dos casos no guarda nada. Si funciona, lo guarda en el fichero `0600` y devuelve `{"released": n}` sin el token. Misma defensa CSRF que el resto de comandos. Un formulario que no sea JSON del mismo origen recibe `403` |

#### El escritorio y el login

La interfaz es el escritorio. Nginx lo sirve en el puerto 5174 y reenvía `/api`,
`/config` y `/healthz` a `web`. En `/api/` el proxy no bufferiza y espera 3600 s,
para que un SSE (consola, razonamiento, transcripción) no se corte en un
silencio. `POST /api/stack/up` sigue con su espera de 360 s. `web` no sirve
ese build: la raíz y cualquier ruta que no sea la API responden `404`. Un
`GET /api/inexistente` sigue siendo `404` JSON; no hay un HTML que capture
`/api/*` ni `/healthz`. Quién entra y qué ve lo decide el cliente con
`GET /api/session`, y quién puede ejecutar, la API con el `403` del rol.

El dial `panel_public_url` es la URL del escritorio que llevan los avisos
(de fábrica, `http://localhost:5174`). Vacío, el aviso sale sin enlace. El
formulario de la sesión de Claude está en Despliegue → Credenciales, no en
una ruta `/claude` de `web`.

**Entrar** es `POST /api/session` con nombre y contraseña; el servidor deja la
cookie `HttpOnly` y el escritorio entra. La primera visita, si
`GET /api/setup` dice `required`, el mismo formulario crea al operador
(`POST /api/setup`). **Salir** es `DELETE /api/session`, que borra la fila.
Quien olvida la clave y es el único operador la repone por shell, no por la web. Eso cierra las sesiones ya abiertas de esa cuenta:

```bash
printf '%s\n%s\n' ana 'clave-nueva-larga' | python -m agent_review.panel_password
```

Los comandos **encolan** y no tocan el grafo (spec §5.4/§5.5): cancelar marca la review
(o encola el `request` marcado si estaba pausada) y el worker aborta en la frontera de
nodo o al desencolar. Una pausa de fix no se marca: su cancelación encola la wave como
no verificable y el hilo completa. La marca sobrevive al aborto hasta `CANCEL_TTL_S`
para abortar también los jobs rezagados de la review; reintentar la retira. La UI solo
ofrece cada botón en el estado en que aplica y nunca ofrece «cancelar la review» si ya
publicó (solo «cancelar lo pendiente»).

Una pausa humana se **decide** desde la Bandeja del escritorio o desde la ficha de
la review (022). Las dos pasan por el mismo sello que la tarjeta de Teams
([ADR-0030](adr/0030-bandeja-web-de-la-decision.md)): vale la primera respuesta y
la pregunta desaparece de los dos sitios. El formulario del detalle muestra
cada hallazgo pendiente y envía la `HitlDecision` al endpoint de decisión, que la
construye con `build_decision` y la encola; el worker reanuda el mismo hilo (ADR-0008).
En una pausa de arreglo las opciones son Aprobar, Rechazar y Anotar, y aprobar solo
autoriza a intentar el arreglo. En una de publicación son Publicar y No publicar.
La UI ya no ofrece «Reanudar» en pausas humanas: decidir es la acción. `expired` es del
sistema (TTL) y, en la pausa de publicación, el barrido reanuda con `dropped`.

Con la sesión en la cookie, un comando solo se acepta como `fetch` JSON del mismo
origen (`Content-Type: application/json`, y `Origin`/`Sec-Fetch-Site` del propio panel
si vienen): es la defensa contra CSRF, porque el navegador manda la cookie también en un
formulario que dispare otra web. Con la cabecera `X-Panel-Session` no se exige.

El **actor** auditado de un comando (logs y `HitlDecision.actor` de una reanudación)
es siempre el usuario de la sesión; el cuerpo de la petición no puede cambiarlo.

La cabecera `X-Panel-Session`, si viene, es el id de la sesión, el mismo valor
que la cookie. No está en el `.env`. El actor de un comando es el nombre de
usuario de quien ha entrado; un `lector` recibe `403` en cualquier comando. La
`review_key` lleva `/`: el endpoint de recorrido la acepta entera.

### Messaging endpoint del bot (`teams-bot`)

El *messaging endpoint* del Bot Framework vive en el proceso `teams-bot`, **no** en
`api`. Un único ingress/TLS enruta `POST /api/messages` hacia él (C2). El SDK
valida el JWT del Bot Framework: un token inválido o ausente responde `401` antes
de llegar a los handlers.

| Método | Ruta | Auth | Respuestas |
|---|---|---|---|
| `POST` | `/api/messages` | JWT del Bot Framework | `200` (actividad procesada); `401` si el JWT no es válido |
| `GET` | `/healthz` | Bearer `TEAMS_BOT_SHARED_SECRET` | `200`; `401` sin credencial |

Las acciones de la tarjeta (`Action.Execute` / fallback `Action.Submit`) llegan a
`/api/messages`, se traducen a marcas o a una `HitlDecision` con `build_decision` y
se **encolan** en `reviews:jobs`. El bot no reanuda el grafo. Al encolar, borra
el mensaje de la tarjeta. Un aviso `withdraw` (lo encola la bandeja o el propio
bot cuando Teams está activo) hace lo mismo, y un barrido borra las tarjetas
cuya pausa ya no está en el inbox.

Solo se aceptan acciones que vengan del **canal capturado** (`reviews:teams:channel`)
y, si `TEAMS_BOT_TENANT_ID` está fijado, de ese tenant. Las demás reciben «Esta
conversación no es el canal de decisión de las reviews.». Sin `TEAMS_CHANNEL_ID`,
el canal es la primera conversación de tipo `channel` que ve el bot; un grupo, una
reunión u otro canal se ignoran, y moverlo es `redis-cli DEL reviews:teams:channel`
más una actividad en el canal nuevo. Con `TEAMS_CHANNEL_ID`, solo ese id se
recuerda y solo ese acepta acciones: una captura previa distinta se sustituye
cuando llega una actividad de ese id, que es la que trae el `service_url`. Hasta
entonces no hay publicación proactiva.

### Workspaces del `sandbox-runner`

El runner expone, además de `/verify`, los endpoints de **workspace de lectura**
([016](iniciativas/archivo/016-lector-de-contexto/spec.md), [ADR-0018](adr/0018-workspace-de-lectura-en-el-runner.md)).
Los usa el worker (y en el futuro el verificador de 009) con el mismo bearer
`SANDBOX_RUNNER_TOKEN`; no están publicados al exterior (el runner no publica
puertos). Una petición sin bearer —cuando hay uno configurado— da `401`.

| Método | Ruta | Cuerpo / query | Respuestas |
|---|---|---|---|
| `POST` | `/workspaces` | `{repo, head_sha, base_sha, denylist?}` | `200 {workspace_id, expires_at}`. Idempotente por `(repo, head_sha)`. `ref=base` se sirve en el merge-base de `head_sha` y `base_sha`, no en `base_sha`; sin merge-base no se sirve |
| `GET` | `/workspaces/{id}/file` | `path`, `ref=head\|base`, `start`, `end` | `200 {content}`; `404` si no existe; `403` si la ruta está vetada |
| `POST` | `/workspaces/{id}/grep` | `{pattern, glob?, max_matches?}` | `200 {matches}` (`path:line: texto`) |
| `GET` | `/workspaces/{id}/tree` | `path` | `200 {entries}` |
| `GET` | `/workspaces/{id}/blame` | `path`, `start`, `end` (como máximo 40 líneas) | `200 {content, total_bytes, truncated}`. Una línea anterior al merge-base sale como «anterior a este cambio», sin autor ni fecha. `403` si la ruta está vetada; `404` si no existe |
| `GET` | `/workspaces/{id}/log` | `path` | `200 {content}` con hasta 20 commits entre el merge-base y `head` que tocan el fichero |
| `GET` | `/workspaces/{id}/commit` | `sha` (7–40 hex, de ese rango) | `200 {content}`: mensaje y ficheros no vetados, sin parche. Un sha de fuera es `400` y no devuelve el commit |
| `GET` | `/workspaces/{id}/diff` | `base`, `head` (los dos sha, 7–64 hex) | `200 {content}`: `git diff` entre el merge-base y `head`. Un sha que no es hex es `400`. Una ruta vetada no sale en el texto. Lo usa `DiffSource` cuando el diff de la API no cabe ([060](iniciativas/archivo/060-revision-por-grupos/spec.md)) |
| `DELETE` | `/workspaces/{id}` | — | `200 {deleted}` |

Sin merge-base, `blame`, `log` y `commit` responden `200` con `no hay base`.
Un `{id}` desconocido (caducado, desalojado o perdido en un reinicio) da `410` en
`file`, `grep`, `tree`, `blame`, `log` y `commit`; el `404` de `file` (y de `blame`) es solo «el fichero no existe en el
commit». Un workspace caduca por TTL (`SANDBOX_WORKSPACE_TTL_S`) y se relanza con otra llamada
a `POST /workspaces`; el lector del worker lo hace solo, una vez, al recibir `410`. El veto de rutas (`context_denylist:` del perfil publicado) llega en `denylist` y lo aplica el
runner; sin él, usa el veto por defecto del código: una ruta vetada da `403` y no aparece en `grep`.

### Consola en vivo del `sandbox-runner`

El runner expone también `GET /verify/{run_key}/console`, la **consola en vivo** de una
verificación ([019](iniciativas/archivo/019-panel-de-operacion/spec.md) §5.6, W5/W8/W9): un
*stream* SSE (`text/event-stream`) con el `stdout`/`stderr` del contenedor **a medida que
se ejecuta**, que el `web` proxya y el panel pinta. Acepta el bearer compartido
`SANDBOX_RUNNER_TOKEN` o el de **solo lectura** `SANDBOX_CONSOLE_TOKEN`, que es el que
recibe el `web`: así el panel sigue una verificación sin poder lanzar otras.

| Evento | `data` | Cuándo |
|---|---|---|
| `hello` | `{run_key}` | Al engancharse al stream |
| `line` | `{seq, stream, text}` (`stream` = `stdout` \| `stderr`) | Por cada línea emitida |
| `end` | `{run_key}` | Al terminar la verificación; el stream cierra |

El buffer vive **en la memoria del runner**, indexado por `run_key` y con tope de líneas
y de verificaciones terminadas; es **efímero**: no se persiste, **no** entra en el
`VerifyReport` y un reinicio del runner lo pierde. Por eso un `run_key` desconocido
(nunca visto, desalojado o perdido en un reinicio) da `404`, no un informe alterado. El
`run_key` lleva `/` y `:`, así que va tal cual (el parámetro es *path*). El canal fiable
de la verificación sigue siendo el `POST /verify` bloqueante: la consola es
*best-effort* y su caída no afecta a la verificación (W8).

---

## 6. Verificación

| Nivel | Comando | Qué demuestra |
|---|---|---|
| CI local | `make ci` | `ruff check`, `ruff format --check`, `mypy` estricto, `pytest` (`live` excluido) y `docs-check` |
| Smoke nivel 1 (sin red) | `uv run pytest tests/test_e2e_tooling.py tests/test_worker.py tests/test_graph.py tests/test_hitl_e2e.py tests/test_teams_bot_service.py tests/test_fix_e2e.py -v` | Artefacto → grafo → inline/resumen; pausa → tarjeta/CLI → reanudación → outbox, con fakes |
| Lectura real | `REVIEWS_LIVE_PR=417 uv run pytest tests/test_live_twg.py -m live` | El contrato de `twg` contra Bitbucket (solo lectura) |
| Smoke nivel 2 | `scripts/smoke-nivel2.sh <PR_ID> [PIPELINE_ID]` | Prepara Redis y Postgres (`scripts/up.py preparar`), levanta el stack, firma y deposita el artefacto, y espera la publicación real |

**Criterio de aceptación del nivel 2.** En el PR deben aparecer:

- un inline por hallazgo anclado (≤ 20, los más graves primero);
- **un** resumen con la marca `:ok`;
- **una** tarjeta en Teams.

Reenviar el mismo `pipeline_id` no vuelve a publicar; un `pipeline_id` nuevo sí. Una
firma inválida o ausente da `401`.

> Última ejecución real: 2026-10-11, PR 430 de `cqm/emotivoo-v2`. Resultado: 4 inline
> + resumen; scope de 67 → 10 ficheros; ~15 s por review. Teams quedó en no-op: el
> bot (iniciativa 013) aún no está instalado en el tenant (T10).

---

## 7. Diagnóstico

| Síntoma | Causa probable | Qué hacer |
|---|---|---|
| El POST del CI devuelve `202 pendiente` y no pasa nada más | Faltan herramientas esperadas | Tras el TTL, `GET /pending` lista la clave en `expired`; el worker la degrada y la encola. Revisar `expected_tools` del perfil |
| La review se publica como «incompleta» | El artefacto no llegó a tiempo o no se pudo leer | Revisar el `POST` del CI y la plantilla `TOOLING_OUTPUT_TEMPLATE`. Es lo esperado en una pasada degradada: se encola justo porque el artefacto no llegó, así que declara `phpstan=missing` a propósito. Si sale **completa** con un artefacto que falta, es un bug: la persona estática tiene que declarar `MISSING` |
| «0 hallazgos» sospechoso | La review está incompleta o es parcial (código o configuración sin leer por presupuesto, tamaño o fallo del modelo) | El resumen lleva la cabecera «Review parcial» con cada fichero y su motivo; en los logs, `Review INCOMPLETA` o `review parcial`. Si el motivo es `too_large`, subir `llm_batch_max_chars`; si es `budget`, `llm_budget_tokens_per_pr` |
| `200 duplicado` en un reintento legítimo | La clave se reclamó en un intento anterior que terminó bien | Usar un `pipeline_id` nuevo; las claves caducan a los 7 días |
| Job en la DLQ | Se agotaron los intentos del dial `max_review_attempts` | En el panel, el enlace de la review abre el log de los intentos (`error` de la entrada). A mano: `redis-cli LRANGE reviews:jobs:dead 0 -1`. Corregir la causa y reinyectar `request` con `RPUSH reviews:jobs`, o «Reintentar» |
| Review pausada que nadie ve | El inbox se perdió (Redis) | La reconciliación horaria la repone; también basta reentregar el job |
| Decisión «descartada: el hilo ya estaba completado» | Ganó el `expired` del TTL | Es esperado: la review ya se publicó como «sin decisión» |
| «ya completada en su hilo» al volver a lanzar | El grafo terminó **completo** | No se repite: repetir publicaría dos veces. Si terminó **incompleta**, el worker borra el hilo y la vuelve a ejecutar |
| Worker reiniciándose en bucle | Faltan secretos en producción, falta `twg` o Postgres no responde | Mirar el primer error del arranque: dice el **nombre** del secreto que falta |
| Fix `not_verifiable` | Sin digest, sin runner, sin fixer, o el runner rechazó la petición | La razón aparece en el inline y en el log `Fase 3:`. Si vino de un TTL (`FIX_VERIFY_TTL_S`), revisa que el `fix-worker` esté arriba |
| La review pausa "en verificación" y no cierra | La wave no vuelve: `fix-worker` caído o runner sin responder | `docker compose logs -f fix-worker`; la wave vence por TTL y queda `NOT_VERIFIABLE` |
| Worker «sano» pero sin avanzar | `twg` lento o una review larga (LLM) | El latido solo mide que el proceso vive; mirar el último `Procesando review`. El sandbox ya no bloquea al worker (E7) |
| «¿En qué nodo está ahora?» | El progreso del worker (019) | Con `PROGRESS_ENABLED=true`: `redis-cli HGETALL reviews:active:<review_key>` da el nodo en curso, su `started_at` y cuántas ramas del fan-out siguen. En «En vuelo» el panel enseña el tiempo de ejecución derivado de ese `started_at`, no la fecha. Sin marca y con el latido fresco, el worker vive pero no está ejecutando ningún nodo (entre reviews). Un `started_at` muy antiguo con la marca viva delata un nodo colgado, no un worker muerto |
| «¿Qué está pensando el revisor?» | El razonamiento de los revisores (021) | Con `REASONING_STREAM_ENABLED=true`: en la ficha, el icono Razonamiento abre esa pestaña, o `redis-cli XRANGE reviews:reasoning:<review_key> - +`. Un lote con `fallo` lleva el motivo (sin presupuesto, error del modelo) |
| El log del arranque dice «Aviso: el valor de POSTGRES_PASSWORD también aparece en la ruta o el nombre del proyecto» | El secreto forma parte de un texto que el log enseña (en desarrollo, `POSTGRES_PASSWORD=reviews`) | No se tapa para que el log se pueda leer. Pon un valor que no salga en otro sitio |
| **Subir la rama** dice que no está el agente SSH, y en el host funciona | `stack-status` monta el socket que había al crearlo | Desde una terminal con `SSH_AUTH_SOCK`, `docker compose up -d --force-recreate stack-status` |
| `docker compose up` dice que no existe `~/.gitconfig` o `~/.ssh/known_hosts` | `stack-status` los monta y Compose no los crea, para no dejar carpetas de root en el home | `make up` los crea vacíos |
| «Arrancar el resto» dice «No se pudo arrancar el resto» | Compose falló, `stack-status` no tiene el cliente o un fichero falta | Botón **Log** junto al buscador: la última línea roja dice el paso y el error (por ejemplo, `FileNotFoundError: … 'docker'` si la imagen no trae el cliente; se arregla reconstruyendo `stack-status`). Sin escritorio, `make logs S=stack-status` |
| Una sesión del analista acaba `fallida` nada más empezar | Falta algo que comprueba antes de gastar: `ANALYST_GITHUB_TOKEN`, la sesión de Claude o la marca de red de `analista-egress` | El motivo está en la sesión. El token se pone en Despliegue → Arranque y la sesión de Claude, en Despliegue → Credenciales. Si es la red, `docker compose logs analista-egress` |
| El PR del analista dice «no juzgada» | El `juez` no dio señales en 10 minutos, se reinició a mitad, su red no está cerrada o la rama toca el examen | El motivo está en la sesión y en el PR. `docker compose ps juez juez-egress` y sus logs. Las cifras del PR son entonces las de Claude; la rama no se vuelve a juzgar sola |
| Con `aplica`, la sesión dice que alguien ha cambiado ajustes desde la medida | Se publicó otro valor en algo que lee el grafo mientras se medía, y ya no es lo que se midió | La ficha nombra los diales. Publica la propuesta a mano si sigue valiendo, o lanza otra sesión |
| Con `aplica-todo`, la sesión dice que `main` no exige el CI en verde | GitHub aceptaría el PR en el acto. Falta la protección de la rama o su check obligatorio | Protege `main` con «Lint, tipado y tests» obligatorio y la rama al día, y activa *Allow auto-merge* en los ajustes del repo |
| El `juez` contesta «inválida» porque «el modelo no respondió» | Una pasada falló tres veces, con un minuto entre ellas. Casi siempre es el cupo del proveedor, que comparten las reviews, las mediciones y los scripts | `docker compose logs analista-gateway` enseña los `429`. Repite la sesión cuando no haya nada más gastando ese cupo |
| El `juez` contesta siempre «muestra insuficiente» | Los vistos mejoran, pero no hay casos apartados con los que confirmarlo, tienen menos de cinco fallos anotados o la base no los dio | El motivo está en la sesión. Los casos los carga una persona |
| Un worker se cae o `api` no contesta | El proceso escribió el motivo en su salida y el contenedor sigue | En Servidores, **Logs** abre «Log de \<servicio\>» en el grupo del log del arranque. Es un volcado: **Recargar** vuelve a leer. `docker compose stop worker` deja el contenedor y el log; `make down` borra el contenedor y, con él, el log. Sin escritorio, `make logs S=worker` |
| El escritorio no deja entrar con una contraseña buena, o todo da `502` | El nginx del escritorio llama a una IP vieja de `web`: el log del escritorio dice `connect() failed (111: Connection refused) while connecting to upstream` | nginx vuelve a resolver `web` cada 10 s (`resolver` en `escritorio/nginx.conf`): espera unos segundos y reintenta. Si sigue, `docker compose exec escritorio nginx -s reload`. `curl -X POST localhost:8090/api/session` prueba `web` sin pasar por nginx |
| El escritorio no arranca o da `401` en todo | El servicio `web` o `escritorio` está parado, o no hay sesión | `make up`, y `make logs S=web` si no arranca. La primera visita en el escritorio crea el usuario. Una cookie vieja, la del token, ya no vale |
| Lancé una review y no aparece en ninguna sección | El job está aparcado en `reviews:claude:parked`: sin sesión de Claude, el worker no ejecuta el CLI | En el escritorio, Reviews filtra las aparcadas: dice el motivo y qué lo desatasca. `session` se resuelve en Credenciales; `quota` y `ceiling` no vuelven solos. A mano, `redis-cli LRANGE reviews:claude:parked 0 -1` |
| Cambié el escritorio y sigue igual | Nginx sirve el build de la imagen, no el fuente | `make up` (reconstruye). Para iterar, `make escritorio-dev` (Vite en `:5174`, proxy al `web` de `:8090`) |
| El panel ve la cola pero no el recorrido | El pool de lectura de Postgres no abrió (`DATABASE_URL`) | El estado de Redis es independiente: `/api/state` funciona y `/api/trace/{key}` da `404` con el fallo en el log del `web` |
| Cancelar no surte efecto | La marca no llegó, o la review no pasa por una frontera | `redis-cli EXISTS reviews:cancel:<review_key>`; si está, la review corre: la cancelación se aplica al empezar el **siguiente nodo** (un nodo entero de latencia). Si estaba pausada, el comando encola el `request` marcado y el worker lo aborta al desencolar |
| Un reintento termina cancelado, o un job de la review se descarta solo | Queda la marca de cancelación (*tombstone*, `CANCEL_TTL_S`) | Es esperado: aborta los rezagados de una review cancelada. «Reintentar» desde el panel la retira; a mano, `redis-cli DEL reviews:cancel:<review_key>` |
| Un comando da `403` con un operador | La sesión va por cookie y la petición no es JSON del mismo origen | Usar la UI del panel o mandar la cabecera `X-Panel-Session` |
| Cancelada pero el PR ya tiene comentarios | Publicó antes de cancelar | Es esperado (W6/R2): cancelar no despublica. La UI solo ofrece «cancelar lo pendiente» en ese estado |
| La consola del sandbox da `404` | El `run_key` no está en el buffer del runner | Es efímero (W5): un reinicio del runner lo pierde y una verificación terminada se desaloja. El informe sigue en `POST /verify`; la consola es *best-effort* |
| La consola no muestra nada | El runner no responde, o `SANDBOX_CONSOLE_TOKEN` no está en `data/stack.env` (o no coincide con el del runner: el runner da `401`) | El proxy degrada a `404` sin tumbar el panel; revisar `docker compose logs -f sandbox-runner` |
| La review de Claude acaba en la DLQ con «Stdout de Claude invalido» y el log del CLI dice `bwrap: No permissions to create a new namespace` | El contenedor no puede crear el user namespace. Cada `Bash` falla, Claude devuelve `status: failed` y eso no es una lista de hallazgos | `claude-runner` tiene que llevar `seccomp=unconfined` y el perfil `apparmor=agent-review-claude-runner` a la vez ([ADR-0033](adr/0033-skill-fuera-del-nucleo.md)). Recrear el servicio. Reintentar el job no lo arregla |
| Igual, pero el CLI dice `apply-seccomp: write /proc/self/setgroups (nested userns is capability-restricted…): Permission denied` | El contenedor corre `unconfined` en un host Ubuntu: el perfil `bwrap` del host se engancha a `/usr/bin/bwrap` y pasa al sandbox a `unpriv_bwrap`, sin capacidades. En `journalctl -k` aparece `profile="unpriv_bwrap" capname="sys_admin"` | `make apparmor` y recrear `claude-runner` con el perfil propio ([ADR-0040](adr/0040-perfil-apparmor-del-runner.md)). `docker inspect --format '{{.AppArmorProfile}}'` del contenedor tiene que decir `agent-review-claude-runner`. Después, reintentar desde la DLQ |
| `claude-runner` no arranca: `apparmor failed to apply profile` / `profile not found` | El host tiene AppArmor y el perfil `agent-review-claude-runner` no está cargado | `make apparmor` (o `scripts/apparmor-claude-runner.sh`) y `make up` |
| La review de Claude acaba en la DLQ con «Stdout de Claude invalido» y el log del CLI dice `bwrap: Can't mount proc` | El user namespace existe y `bwrap` no puede montar un `/proc` nuevo. Cada `Bash` falla antes del diff | El `settings.json` tiene que traer `enableWeakerNestedSandbox` ([ADR-0033](adr/0033-skill-fuera-del-nucleo.md)). Reconstruir y recrear `claude-runner`. Reintentar el job antes de eso vuelve a gastar una llamada igual |
| No llegan avisos a Teams | `teams-bot` caído, sin canal capturado (C14) o el dial `teams_enabled` apagado | `docker compose logs -f teams-bot`; `LLEN reviews:notices` (la outbox acumula); instalar el bot en el canal dedicado (T10) |
| La tarjeta no reanuda y el CLI sí | Acción no llegó al ingress o JWT inválido | Mirar `401` en `/api/messages`; el CLI/HTTP es el respaldo (C9) |
| La tarjeta responde «no es el canal de decisión» | La acción viene de otra conversación o de otro tenant, o aún no hay canal capturado | Buscar `Accion de tarjeta de … rechazada` en los logs del bot; `GET reviews:teams:channel` dice cuál es el canal. Si está mal, ver §5 (mover el canal) |
| Aviso perdido en la outbox | Payload ilegible (no valida como `ChatNotice`) | Está en `reviews:notices:dead` con el texto en `raw` |
| «Hacerla oficial» se niega con un motivo de medida | La grabación no se puede reproducir con el código de `web`: huella de prompt o caso cambiada, o lote sin cubrir | Regrabar la candidata con el código de la rama. Si la medida era válida con otro código, `web` lleva una imagen vieja: `make up` y reintentar. El CI reproduce todas las oficiales (`test_toda_grabacion_oficial_se_puede_medir`) |
| El CI falla en `test_toda_grabacion_oficial_se_puede_medir` | Una grabación oficial ya no se puede reproducir con el código de la rama (un prompt cambió y no se regrabó) | El test nombra el caso, el fichero y el motivo. Regrabar esa oficial (`RECORD=1`) o corregir el código |

Fallos históricos que solo afloraron con Docker y ya están corregidos:

- `redis-py` 8 imponía un `socket_timeout` de 5 s que mataba el `BLPOP`.
- `contracts/` no se copiaba a la imagen.
