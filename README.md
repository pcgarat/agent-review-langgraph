<p align="center">
  <img src="logo.png" alt="Agent Review" width="220">
</p>

# Agent Review LangGraph

Agente de code review para los pull requests de **un** repositorio. Espera a que el
CI le entregue la salida de las herramientas estáticas, revisa el diff, decide qué
hacer con cada hallazgo según una política versionada y publica el resultado en el
PR. Si la política lo pide, se pausa hasta que una persona responde, y puede
proponer un arreglo verificado en un sandbox.

**Nunca escribe en el repositorio revisado.** Lo más lejos que llega es un
comentario con una sugerencia, y solo después de comprobar el parche en un
sandbox con la misma imagen que el CI.

El detalle de cómo está construido vive en
[`docs/arquitectura.md`](docs/arquitectura.md). Esta página explica qué hace y
cómo dejarlo corriendo la primera vez.

---

## Qué hace con un pull request

La review no arranca al abrir el PR. Arranca cuando han llegado los artefactos
que el perfil espera (hoy, la salida de PHPStan). Si alguno no llega a tiempo,
publica una review degradada que lo dice: no publica un «limpio» sin haber
mirado.

```mermaid
flowchart LR
    PR["PR abierto"] --> CI["CI ejecuta<br/>PHPStan y compañía"]
    CI -->|"artefacto firmado"| AGENTE["Agent Review"]
    AGENTE -->|"comentarios inline<br/>+ resumen"| PR
    AGENTE -->|"aviso y tarjeta<br/>de decisión"| TEAMS["Teams"]
    TEAMS -->|"aprobar · descartar"| AGENTE
```

1. **Lee** el diff y aparta el ruido: lockfiles, generados, `vendor/`.
2. **Revisa** con varios revisores a la vez. `standards` convierte el artefacto
   de PHPStan en hallazgos. Las personas de modelo (`correctness`, `security`,
   `arch` y las de `ce-code-review`) solo entran si están activadas y tienen un
   modelo asignado.
3. **Decide** por cada hallazgo, con la política de autonomía (un dial que se
   publica desde la interfaz).
   La primera regla que encaja gana. Las acciones van de «solo comentar» a
   «preguntar a una persona» o «intentar un arreglo».
4. **Pausa** si alguna acción necesita a una persona. El estado queda en
   Postgres y la review sigue desde ahí cuando llega la decisión (Teams, el CLI
   o la API). Si nadie responde a tiempo, se publica igual.
5. **Publica** comentarios en las líneas del diff y un resumen en el PR. Un
   arreglo aprobado se verifica fuera del grafo y, si pasa, se publica como
   sugerencia.

El techo `max_autonomy` manda sobre las reglas. Hoy vale `report`: todo se
publica como comentario y el agente no pausa ni propone arreglos. Subirlo es
publicar otro valor en `/config`, no un cambio del grafo. Un fichero o un tema protegido (auth,
migraciones, secretos) no se arregla nunca, aunque una persona lo apruebe.

Cada ejecución es un grafo de LangGraph
([`src/agent_review/graph/build.py`](src/agent_review/graph/build.py)). El estado
se guarda después de cada nodo: si el proceso se cae, la review continúa, no
vuelve a empezar. Los nodos, la política y los flujos están dibujados en
[`docs/arquitectura.md`](docs/arquitectura.md).

---

## De qué está hecho

Cinco procesos en Docker Compose, más Postgres y Redis. Se hablan por colas, así
que uno caído no tira a los demás.

| Proceso | Qué hace |
|---|---|
| `api` | Recibe el artefacto del CI (`POST /webhook/tooling`, firmado), lo guarda y encola la review cuando están todos. También recibe las decisiones humanas. Escucha en el puerto `8000`. |
| `worker` | Ejecuta el grafo, una review cada vez. Lee el diff y publica en Bitbucket o GitHub. |
| `teams-bot` | Publica avisos y convierte la tarjeta de Teams en una decisión. Sin trabajo mientras el dial `teams_enabled` esté apagado. |
| `fix-worker` | Manda cada parche al sandbox y devuelve el resultado. No publica nada. |
| `sandbox-runner` | Aplica el parche y corre las recetas del perfil, aislado. Sin trabajo mientras el dial `sandbox_enabled` esté apagado. |

`make up` levanta el escritorio (`http://localhost:5174`), el panel (`web`) y
Postgres y Redis. El resto —`api`, workers, sandbox, `claude-runner`, el gateway
y Teams— se arranca desde Despliegue → Arranque. Qué motor usa cada review lo
decide el dial `review_engine`, que se publica desde el escritorio y vive en
Postgres.

Lo que más se toca, sin cambiar código:

| Dónde | Qué controla |
|---|---|
| Diales, en `/config` o el escritorio | Motor y modelos, techo `max_autonomy` y política, registro de modelos, perfil del repo (imagen del CI, checks, herramientas esperadas), topes y qué integraciones están encendidas. Viven en Postgres y se aplican sin reiniciar ([`docs/operacion.md`](docs/operacion.md) §2) |
| Despliegue → Arranque | Secretos y direcciones del resto del stack (`data/stack.env`, no se versiona) |
| `.env` | Solo `POSTGRES_PASSWORD`. Lo reescribe `make up` |

---

## Primera puesta en marcha

El primer arranque deja el agente en modo **solo informe**: comenta el PR, no
pausa, no escribe en Teams y no verifica arreglos. Es lo que siembran las
migraciones de la base de datos (`max_autonomy=report`, Teams y sandbox apagados);
el motor y los revisores de modelo sembrados son los de `secrets/dev.env` del
2026-12-05 ([`docs/operacion.md`](docs/operacion.md) §2, «Migraciones»).
Encender el resto va después, cuando este camino ya publica en un PR real.

Hace falta Docker con el plugin Compose, `uv`, `sops`, `age` y tu llave privada
de age en `~/.config/sops/age/keys.txt` (la ruta por defecto de sops; no hay que
exportar nada). La llave no está en el repo: pídela o genera la tuya
([`secrets/README.md`](secrets/README.md)). Para el repo de Bitbucket que viene
por defecto hace falta también el binario [`twg`](bin/README.md).

### 1. Meter `twg` en la imagen

Solo con `VCS_PROVIDER=twg`. El binario se copia **al construir** la imagen; si
falta, el fallo aparece en la primera review, no en el arranque.

```bash
cp ~/.local/bin/twg bin/twg
```

`bin/twg` no se versiona. El detalle está en [`bin/README.md`](bin/README.md).

### 2. Levantar el sistema

```bash
make up
```

Levanta el escritorio y lo que necesita para entrar y configurar. No pide la
llave de age ni las credenciales de terceros: si puede descifrar
`secrets/dev.env`, importa esas claves a `data/stack.env` la primera vez. Acaba
con la URL del escritorio (`http://localhost:5174`) y la del panel
(`http://localhost:8090`). El detalle está en
[`docs/operacion.md`](docs/operacion.md) §1.

`.env` queda solo con `POSTGRES_PASSWORD`. El resto se edita en Despliegue →
Arranque. `make env-edit` sigue sirviendo para el fichero cifrado, que es el
origen de la primera importación. Lo que el perfil `stack` necesita para el VCS:

| Proveedor | Variables |
|---|---|
| **Bitbucket** (`VCS_PROVIDER=twg`, por defecto) | `TWG_BBC_TOKEN`, API token *scoped* del actor de servicio (no la sesión personal), con `TWG_USER`, `BITBUCKET_WORKSPACE` y `BITBUCKET_REPO` |
| **GitHub** (`VCS_PROVIDER=github`) | `GITHUB_TOKEN`, PAT *fine-grained* con `pull_requests: write` y `contents: read`, con `GITHUB_OWNER` y `GITHUB_REPO`; no hace falta `twg` |

El contrato completo de secretos, qué es obligatorio en producción y cómo se
rota está en [`docs/operacion.md`](docs/operacion.md) §2 y §3.

### 3. Comprobar que responde

```bash
make status        # contenedores, URLs y prueba de cada credencial
make logs          # logs del worker (make logs S=api para otro servicio)
```

`make down` lo para sin borrar datos: los diales del panel, la sesión de Claude y
las reviews sobreviven. `make reset` borra las reviews y conserva la
configuración. `make help` enseña las órdenes del día a día y `make help-all`,
todas.

### 4. Lanzar la primera review

Hace falta un PR real del repo configurado y un artefacto de PHPStan. El script
de smoke levanta el stack si no está arriba, firma el cuerpo y lo entrega como
lo haría el CI:

```bash
make smoke PR=<id>
```

Equivale a `scripts/smoke-nivel2.sh <id>`. Necesita `uv`, `jq`, `openssl`, `curl` y,
en Bitbucket, `twg` en el `PATH`. Por defecto manda el fixture
`tests/fixtures/phpstan/analysis.json`; para que los comentarios caigan en
líneas de ese PR, pasa la salida real con `PHPSTAN_ARTIFACT=/ruta/al/report.json`.

En el PR deben aparecer comentarios inline (como mucho los que el artefacto
ancla al diff) y un resumen. Reenviar el mismo pipeline no publica otra vez.

El CI del repo puede hacer el mismo `POST` en cada pipeline. El cuerpo, la
cabecera `X-Reviews-Signature` y los códigos de respuesta están en
[`docs/operacion.md`](docs/operacion.md) §4 y §5. Sin ese paso, la review espera
el artefacto y, al vencer el plazo, publica una pasada degradada.

---

## Qué encender después

Nada de esto hace falta para la primera review. Los interruptores y el techo son
diales: se publican en `/config` (o en el escritorio) y valen desde el siguiente job,
sin reiniciar. Un interruptor solo se enciende si sus secretos están en
`data/stack.env` (Despliegue → Arranque) y el perfil `stack` está en marcha.

| Quieres… | Qué cambiar |
|---|---|
| Revisores de modelo y arreglos propuestos | `LLM_API_KEY` en Arranque, un binding en el dial `models_registry` y el dial `llm_reviewer_enabled` encendido. |
| Que una persona decida antes de publicar o de arreglar | Publica el dial `max_autonomy` en `fix_with_approval` o más. La decisión entra por Teams, `agent_review decide` o `POST /reviews/{review_key}/decision`. |
| Avisos y tarjeta en Teams | La identidad del bot en Arranque y el dial `teams_enabled` encendido. El alta en el tenant sigue pendiente. |
| Ver la cola y decidir desde el navegador | `make up` y abre `http://localhost:5174` (o el panel en `http://localhost:8090`, o el `PANEL_PORT` de `.env`). La primera visita crea el usuario. |
| Revisar con el CLI de Claude | Arranca el resto, publica `review_engine = claude` y pega el token en Credenciales. El checkout reutiliza `GITHUB_TOKEN` o `TWG_BBC_TOKEN`. |
| Verificar un arreglo en el sandbox | Las cinco condiciones de [`docs/operacion.md`](docs/operacion.md) §2 («Para activar la Fase 3»). Si falta una, el arreglo queda `not_verifiable` y se publica igual. |

---

## Desarrollo

```bash
make install     # uv sync con extras dev; hace falta Python 3.11+
make ci          # ruff, formato, mypy estricto, pytest y docs-check
make eval        # gold set de la review, sin red (TOOLS=1, RECORD=1, LIVE=1…)
make help-all    # el resto de órdenes
```

Cómo añadir un revisor, un adaptador o un proveedor, y qué no se puede romper:
[`docs/desarrollo.md`](docs/desarrollo.md).

---

## Documentación

| Documento | Para qué |
|---|---|
| [`CONTEXT.md`](CONTEXT.md) | Qué significa cada término |
| [`docs/arquitectura.md`](docs/arquitectura.md) | Cómo es el sistema hoy: grafo, flujos, estado, deuda |
| [`docs/operacion.md`](docs/operacion.md) | Variables, secretos, contrato con el CI, API, diagnóstico |
| [`docs/desarrollo.md`](docs/desarrollo.md) | Tests, evaluación, cómo extenderlo |
| [`docs/adr/`](docs/adr/README.md) | Por qué se decidió cada cosa |
| [`docs/iniciativas/`](docs/iniciativas/README.md) | Qué se está construyendo y en qué estado |
| [`docs/edu/`](docs/edu/README.md) | LangGraph explicado con este repo |
