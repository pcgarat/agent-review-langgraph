Última modificación: 2026-12-27 | Creado: 2026-12-27

# Las candidatas se hacen oficiales desde el escritorio

> **Estado:** implementada (2026-12-27, PR #137)
>
> **Implementada:** 2026-12-27. El commit y el push en `src/agent_review/gold_git.py`, que sirve `src/agent_review/stack_status/main.py`; `promote()` en `src/agent_review/eval_jobs.py`; las rutas `/api/eval/candidates/{id}/promote` y `/api/eval/push` en `src/agent_review/web/eval_api.py`; los botones en `escritorio/src/panels/desk/CandidateCard.tsx` y `PushBranch.tsx`; los montajes en `docker-compose.yml` y `scripts/up.py`.

## Objetivo

Que una grabación candidata se pueda hacer oficial desde la pantalla de la
candidata, sin salir a la consola. El operador ve la diferencia, confirma, y el
escritorio escribe el `recorded*.json` en el caso y hace el commit de **ese**
fichero en la rama actual. Subir la rama es otro botón, con un resumen de lo
que saldría y una confirmación.

Hoy hacer oficial es `make eval-promover`: escribe el fichero y deja el commit
a una persona ([ADR-0078](../../../adr/0078-el-gold-set-se-opera-desde-el-escritorio.md)).
El escritorio solo enseña la orden para copiarla.

## No-objetivos

- Quitar `make eval-promover`. La consola sigue escribiendo el fichero y no
  hace commit: quien usa `make` revisa el diff y commitea a mano.
- Push en el mismo clic que hacer oficial.
- Force push, amend, cambiar de rama o crear una.
- Promover candidatas de configuración (el YAML de guías, modelos y diales).
- Que el analista de la [088](../088-evaluador-que-afina-el-grafo/spec.md)
  haga oficiales las grabaciones.
- Montar `~/.ssh` o un token de GitHub. El push usa el agente SSH del host.

## Decisiones

- **D1 (2026-12-27).** Hacer oficial desde el escritorio escribe el fichero
  **y** hace el commit. El diálogo enseña el caso, el fichero y que el commit
  va a la rama actual. Solo entra ese `recorded*.json`; el resto del árbol
  sucio no se incluye.
- **D2 (2026-12-27).** Solo el operador. La API exige `confirm: true`, igual
  que una medida que gasta.
- **D3 (2026-12-27).** `web` escribe el fichero (`eval_jobs.promote()`) y
  marca la candidata. El commit y el push los hace `stack-status`, que ya ve
  el repo. `web` no monta `.git` ni el socket
  ([ADR-0051](../../../adr/0051-el-panel-no-monta-el-socket.md)).
- **D4 (2026-12-27).** El mensaje del commit es fijo:
  `chore(eval): hacer oficial la grabación de <caso> (<gr-…>)`. El autor es
  `user.name` / `user.email` del repo. El cuerpo nombra al operador. No se
  saltan los hooks. No hay push en ese paso.
- **D5 (2026-12-27).** El botón de push vive en Evaluaciones. Enseña rama,
  remoto, **todos** los commits por delante del upstream y los ficheros
  respecto a él. Sube la rama, no solo el commit de la grabación. Sin
  `--force`. Si la rama no está en `origin`, la crea, y el resumen enseña
  los commits que no están en ninguna rama de `origin` y los ficheros que
  tocan. Si la rama va por detrás o ha divergido, se niega.
  **Enmienda (2026-12-27):** el destino es la rama del mismo nombre en
  `origin`, no el upstream configurado, que puede ser otra rama. El POST
  lleva la rama y el commit del resumen; si ya no son esos, se niega.
- **D6 (2026-12-27).** Las credenciales del push son el agente SSH del host
  (`SSH_AUTH_SOCK`). Si el agente no está, el botón se desactiva y lo dice.
  El commit no depende del agente.
- **D7 (2026-12-27).** `worker` y `eval-worker` siguen montando `tests/eval`
  en solo lectura. En `web`, `./tests/eval` sigue en solo lectura y
  `./tests/eval/gold` entra en escritura, anidado. Tras escribir, el fichero
  pasa al dueño de la carpeta, como `data/stack.env`.

## Diseño o contrato

### Hacer oficial

`POST /api/eval/candidates/{id}/promote` con `{"confirm": true}`.

Antes de escribir, `web` comprueba que el gold set se puede escribir y que
`stack-status` puede hacer commit (hay repo, hay identidad, no hay nada a
medias, el índice no está bloqueado y, si el repo firma, se puede firmar). Si
no puede, no escribe. Si la base falla al marcar la candidata, el fichero
vuelve a ser el de antes y la respuesta es `503`.

Si escribe y el commit falla, la candidata queda oficial en disco y en
Postgres, y la respuesta lo dice: hay que terminar el commit a mano. Si se cortó
la espera, `commit_unknown` dice que no se sabe si se hizo.

`stack-status` solo acepta una ruta
`tests/eval/gold/<caso>/recorded*.json`. Monta `.git` y el gold en escritura;
el resto del repo sigue en solo lectura.

### Push

`GET /api/eval/push` devuelve la vista previa. `POST /api/eval/push` con
`{"confirm": true, "branch", "head"}`, los dos de la vista previa, sube la rama.
Un `504` es «no se sabe si se subió».

### Compose

`stack-status` recibe el agente SSH y `known_hosts`. La identidad de git sale
del `~/.gitconfig` del host, montado en solo lectura. `make up` crea vacíos los
dos ficheros si faltan. Git corre con el UID y el GID del dueño del repo.

## Riesgos

- **Un commit sin mirar** cambia la base de todas las medidas siguientes. El
  diálogo enseña la diferencia y el fichero; no se puede deshacer desde el
  panel.
- **El push sube la rama entera**, no solo la grabación. El resumen lista
  todos los commits que saldrían.
- **El agente SSH en `stack-status`** suma privilegio a un proceso que ya
  tiene el socket. Los verbos de git quedan acotados: un path de grabación,
  commit, push de la rama actual, sin force.
- **Sin el bind del repo** (despliegue que solo tiene la copia de la imagen)
  no se puede escribir ni commitear. La API se niega.

## Criterios de hecho

- Desde la pantalla de la candidata, el operador hace oficial una grabación:
  el fichero queda en el caso, la candidata queda marcada y hay un commit
  que solo incluye ese `recorded*.json`.
- Sin `confirm: true`, la API no escribe ni commitea.
- Un lector no ve el botón. Una huella que no casa, una candidata ya oficial
  o un gold set de solo lectura se niegan sin escribir.
- El botón de push enseña el resumen, pide confirmación y sube la rama. Sin
  agente, no sube.
- `make eval-promover` sigue escribiendo y sin hacer commit.
- `worker` y `eval-worker` siguen sin poder escribir `tests/eval`.

## Preguntas abiertas

Ninguna. El commit, el mensaje fijo, el push aparte y el agente SSH se
cerraron el 2026-12-27.
