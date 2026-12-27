UV ?= uv
EXTRAS ?= dev
# Entorno de los ficheros versionados en `secrets/` (iniciativa 035).
ENV ?= dev
# Plugin (`docker compose`) o binario (`docker-compose`); igual que scripts/smoke-nivel2.sh.
COMPOSE ?= docker compose

.DEFAULT_GOAL := help
.PHONY: reset help help-all install lint format format-check typecheck fix test test-fast test-live docs-check ci \
	eval eval-banco eval-promover eval-completa eval-barrido eval-examen eval-buscar eval-maestro eval-apartar eval-apartados apparmor twg-credentials env env-edit env-check env-reencrypt \
	permisos \
	escritorio-ci escritorio-install escritorio-check escritorio-dev \
	up down logs ps status smoke clean

# `make help` enseña solo las órdenes del día a día, marcadas con `##!` (037 D12).
# `make help-all` enseña todas.

##@ Día a día

# El escritorio y lo que necesita (050). El perfil `stack` se arranca desde él.
# Python directo, sin tuberías: bootstrap y AppArmor ven la terminal.
up: ##! Levanta el escritorio y lo que necesita; el resto se arranca desde él
	COMPOSE="$(COMPOSE)" $(UV) run --extra $(EXTRAS) python scripts/up.py up

# `--profile stack`: sin él, Compose no incluye api, worker, runners ni el
# gateway, y `down` los deja en marcha. Nunca `-v`: los volumenes guardan los
# diales, la sesion de Claude y las reviews. Tambien para el Vite de
# `make escritorio-dev`; el `[n]` evita que pkill mate la propia shell de la
# receta, cuya linea contiene el patron.
down: ##! Para el sistema y el Vite del escritorio. No borra datos
	$(COMPOSE) --profile stack down --remove-orphans
	@pkill -f '$(abspath $(ESCRITORIO))/[n]ode_modules/\.bin/vite' && echo "Vite del escritorio parado" || true

status: ##! Contenedores, URLs y prueba de cada credencial
	COMPOSE="$(COMPOSE)" $(UV) run --extra $(EXTRAS) python scripts/status.py

# `S=` elige el servicio: `make logs S=api`.
logs: ##! Sigue los logs (S=<servicio>, por defecto worker)
	$(COMPOSE) logs -f $(if $(S),$(S),worker)

##@ Dependencias

install: ## Sincroniza el entorno con los extras de desarrollo
	$(UV) sync --extra $(EXTRAS)

##@ Calidad

lint: ## Ruff (solo comprueba)
	$(UV) run --extra $(EXTRAS) ruff check src tests scripts

format: ## Aplica el formato (ruff format)
	$(UV) run --extra $(EXTRAS) ruff format src tests scripts

format-check: ## Comprueba el formato sin escribir
	$(UV) run --extra $(EXTRAS) ruff format --check src tests scripts

typecheck: ## Mypy (strict)
	$(UV) run --extra $(EXTRAS) mypy

fix: ## Arregla lint y formato automaticamente
	$(UV) run --extra $(EXTRAS) ruff check --fix src tests scripts
	$(UV) run --extra $(EXTRAS) ruff format src tests scripts

# `T=` acota a un fichero o expresion: `make test T=tests/test_web.py`.
test: ##! Tests (T=<ruta o -k expr> para acotar)
	$(UV) run --extra $(EXTRAS) pytest $(T)

# La suite es de espera, no de CPU: sin `-n` la marcan los timeouts de conexion.
# Cuatro procesos es el punto dulce medido (11.5 s; con `auto` en 16 nucleos no
# mejora ni baja). `T=` acota y `N=` cambia el reparto. `ci` sigue secuencial a
# proposito: es el contrato con GitHub Actions, donde sobra reloj.
test-fast: ## Tests en paralelo (N=<procesos>, 4 por defecto)
	$(UV) run --extra $(EXTRAS) pytest -n $(or $(N),4) $(T)

# El marcador `live` sale a la red y necesita credenciales reales; pytest lo
# excluye por defecto (addopts), asi que aqui se pide en positivo.
test-live: ## Tests marcados `live` (red y credenciales reales)
	$(UV) run --extra $(EXTRAS) pytest -m live

# Estructura, nombres, cabeceras y enlaces de la documentacion (.agents/rules/).
docs-check: ## Comprueba estructura, cabeceras y enlaces de la documentacion
	$(UV) run --extra $(EXTRAS) python scripts/check_docs.py

# Mismo orden y comandos que .github/workflows/ci.yml. El escritorio entra como
# una comprobacion mas cuando existe `escritorio/`: si los tipos, los tests o el
# build fallan, el `ci` falla aunque Python este verde. Incluye el build porque
# `tsc --noEmit` por separado no ve lo que ve Vite al empaquetar.
#
# Los tests van por `test-fast`: mismos casos y mismos veredictos, repartidos en
# procesos. El workflow de GitHub corre `pytest` a secas, que alli sobra reloj;
# lo que el contrato fija son los comandos, no el reparto.
#
# `npm ci` necesita `node_modules`, que no se versiona. Se instala solo si falta.
ESCRITORIO ?= escritorio
ESCRITORIO_READY := $(wildcard $(ESCRITORIO)/package.json)

ci: lint format-check typecheck test-fast docs-check env-check $(if $(ESCRITORIO_READY),escritorio-ci) ##! Lint, formato, tipos, tests, docs, entorno y escritorio (igual que el CI)

##@ Escritorio (iniciativa 038)

escritorio-ci: ## Instala si falta y comprueba el escritorio (tipos, tests y build)
	@test -d $(ESCRITORIO)/node_modules || (cd $(ESCRITORIO) && npm ci)
	cd $(ESCRITORIO) && npm run typecheck && npm test && npm run build

escritorio-install: ## Instala las dependencias del escritorio (npm ci)
	cd $(ESCRITORIO) && npm ci

escritorio-check: ## Tipos, tests y build del escritorio
	cd $(ESCRITORIO) && npm run typecheck && npm test && npm run build

escritorio-dev: ## Vite en :5174 con proxy a un `web` ya levantado en :8090
	cd $(ESCRITORIO) && npm run dev

##@ Evaluacion de la review

# Una orden con variables (037 D12). Sin grabacion, `make eval` imprime el
# oraculo del gold set y no inventa una medida. `EVAL_COMPARE=<ruta>` pide
# `--case` y anade el delta contra un baseline de ese caso. Por defecto mide el
# grafo de produccion con los diales de fabrica (`recorded_grafo.json`, 088).
#   CONFIG=correctness  la medida de un revisor (`recorded.json`)
#   TOOLS=1     `correctness` con herramientas; lee `recorded_tools.json`
#               para no pisar el baseline sin herramientas (014 RH11)
#   VERIFIER=1  ademas el verificador L2; implica TOOLS
#   RECORD=1    regraba contra el modelo real (red)
#   LIVE=1      mide contra el modelo real sin grabar (red). Con TOOLS=1 o
#               VERIFIER=1 mide `correctness`, no el grafo entero
#   STRICT=1    la guardia sale 1 si una compuerta falla
EVAL_COMPARE ?=
EVAL_MODE = $(if $(LIVE),live,$(if $(RECORD),record,report))
EVAL_TOOLS = $(or $(TOOLS),$(VERIFIER))
EVAL_STRICT = $(if $(STRICT), --strict)
EVAL_CONFIG = $(or $(CONFIG),$(if $(EVAL_TOOLS),correctness))
EVAL_ARGS = $(if $(EVAL_CONFIG),--config $(EVAL_CONFIG) )$(if $(EVAL_TOOLS),--tools $(if $(LIVE),,--recording recorded_tools.json ))$(if $(VERIFIER),--verifier on )$(if $(and $(EVAL_COMPARE),$(filter report,$(EVAL_MODE))),--compare $(EVAL_COMPARE))$(EVAL_STRICT)

eval: ## Gold set: replay sin red (CONFIG=, TOOLS=1, VERIFIER=1, RECORD=1, LIVE=1, EVAL_COMPARE=, STRICT=1)
	$(UV) run --extra $(EXTRAS) python scripts/eval.py $(EVAL_MODE) $(EVAL_ARGS)

eval-banco: ## Matriz fábrica y auto. auto no lee recorded.json
	$(UV) run --extra $(EXTRAS) python scripts/eval.py banco

# La candidata está en el Postgres del compose, que no publica puerto: la orden
# corre en un contenedor de un solo uso de eval-worker, en la red del stack y con
# tu usuario. Monta el gold set con escritura en otra ruta (el de la imagen es de
# solo lectura) y el código del árbol de trabajo encima del de la imagen.
eval-promover: ## Escribe una grabación candidata del escritorio en su caso (CANDIDATA=gr-...)
	@test -n "$(CANDIDATA)" || { echo "eval-promover pide CANDIDATA=gr-..."; exit 2; }
	$(COMPOSE) run --rm --no-deps -T --user "$$(id -u):$$(id -g)" \
	  -v "$(CURDIR)/tests/eval/gold:/promover/gold" \
	  -v "$(CURDIR)/src:/app/src:ro" -v "$(CURDIR)/scripts:/app/scripts:ro" \
	  -e PYTHONPATH=/app/src -e PYTHONDONTWRITEBYTECODE=1 \
	  eval-worker python scripts/eval.py promover --candidata "$(CANDIDATA)" --raiz /promover/gold

# La grabación completa (088 AF13): por caso, todas las personas que admite la
# puerta y el verificador sobre todos los candidatos, sin tope. Avisa antes del
# número de llamadas, graba en vivo y deja una candidata en Postgres, que se
# promueve con `make eval-promover` a `recorded_completa.json`. Por eso corre como
# `eval-promover`: en un contenedor de un solo uso de eval-worker, con su clave
# del proveedor y el código del árbol de trabajo encima del de la imagen (el gold
# set ya lo monta el servicio).
#   CASE=<caso o tests/eval/gold/<caso>>  uno solo; sin él, todo el gold set
eval-completa: ## Grabación completa en vivo; deja una candidata promovible (CASE=)
	$(COMPOSE) run --rm --no-deps -T --user "$$(id -u):$$(id -g)" \
	  -v "$(CURDIR)/src:/app/src:ro" -v "$(CURDIR)/scripts:/app/scripts:ro" \
	  -e PYTHONPATH=/app/src -e PYTHONDONTWRITEBYTECODE=1 \
	  eval-worker python scripts/eval.py record --config completa --sink candidate$(if $(CASE), --case "$(CASE)")

# El barrido (088 AF17) es replay sobre recorded_completa.json: sin red, sin
# contenedor y sin modelo. Un caso sin esa grabación sale inválido con motivo.
eval-barrido: ## Barrido sin coste sobre la grabación completa (CASE=)
	$(UV) run --extra $(EXTRAS) python scripts/eval.py barrido$(if $(CASE), --case "$(CASE)")

# El examen (088 AF20) pone un nodo en vivo y el resto en replay. Gasta modelo.
eval-examen: ## Examen de un nodo: vivo + replay, k pasadas (NODO=, CANDIDATA=, CASE=, K=)
	@test -n "$(NODO)" && test -n "$(CANDIDATA)" || { echo "eval-examen pide NODO=... y CANDIDATA=..."; exit 2; }
	$(UV) run --extra $(EXTRAS) python scripts/eval.py examen --nodo "$(NODO)" --candidata "$(CANDIDATA)"$(if $(CASE), --case "$(CASE)")$(if $(K), --k "$(K)")

eval-buscar: ## Sale con error y no llama al proveedor
	$(UV) run --extra $(EXTRAS) python scripts/eval.py buscar

# El maestro (088 D8) lee el historial de Redis y los hilos de Postgres, que no
# publica puerto: corre en un contenedor de un solo uso de eval-worker, como
# `eval-promover`, con el código del árbol de trabajo. No llama al modelo ni al VCS.
eval-maestro: ## Pistas de una review claude frente a una llm del mismo commit (REPO=, PR=, COMMIT=, JSON=1)
	@test -n "$(REPO)" && test -n "$(PR)" || { echo "eval-maestro pide REPO=owner/nombre y PR=<número>"; exit 2; }
	$(COMPOSE) run --rm --no-deps -T \
	  -v "$(CURDIR)/src:/app/src:ro" -v "$(CURDIR)/scripts:/app/scripts:ro" \
	  -e PYTHONPATH=/app/src -e PYTHONDONTWRITEBYTECODE=1 \
	  eval-worker python scripts/eval.py maestro --repo "$(REPO)" --pr "$(PR)"$(if $(COMMIT), --commit "$(COMMIT)")$(if $(JSON), --json)

# Un caso apartado (088 AF29) no entra en el repo: se carga desde un directorio
# de fuera. Corre en un contenedor de un solo uso de eval-worker, como
# `eval-promover`, con tu usuario, el caso montado en solo lectura y el código
# del árbol de trabajo. Rechaza, antes de lanzar nada, un directorio dentro de
# este árbol o del repo principal (los worktrees viven dentro de él). Cargar
# otra vez el mismo nombre sube la versión.
EVAL_CASO = $(realpath $(CASO))
EVAL_REPO_PRINCIPAL = $(or $(patsubst %/.git,%,$(shell git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)),$(CURDIR))
eval-apartar: ## Guarda un caso apartado en Postgres desde un directorio de fuera del repo (CASO=<dir>)
	@test -n "$(CASO)" || { echo "eval-apartar pide CASO=<dir> fuera del repo"; exit 2; }
	@test -n "$(EVAL_CASO)" && test -d "$(EVAL_CASO)" || { echo "eval-apartar: no existe el directorio $(CASO)"; exit 2; }
	@case "$(EVAL_CASO)/" in "$(CURDIR)"/*|"$(EVAL_REPO_PRINCIPAL)"/*) echo "eval-apartar: $(CASO) está dentro del repo; un caso apartado nunca entra en él"; exit 2;; esac
	$(COMPOSE) run --rm --no-deps -T --user "$$(id -u):$$(id -g)" \
	  -v "$(EVAL_CASO):/apartar/$(notdir $(EVAL_CASO)):ro" \
	  -v "$(CURDIR)/src:/app/src:ro" -v "$(CURDIR)/scripts:/app/scripts:ro" \
	  -e PYTHONPATH=/app/src -e PYTHONDONTWRITEBYTECODE=1 \
	  eval-worker python scripts/eval.py apartar --caso "/apartar/$(notdir $(EVAL_CASO))"

# La medida de los apartados (088 AF30): el árbol de trabajo en solo lectura,
# como `eval-promover`, para medir el código de la rama. La salida solo trae
# cifras agregadas y el veredicto.
eval-apartados: ## Mide los casos apartados; solo cifras agregadas y el veredicto
	$(COMPOSE) run --rm --no-deps -T --user "$$(id -u):$$(id -g)" \
	  -v "$(CURDIR)/src:/app/src:ro" -v "$(CURDIR)/scripts:/app/scripts:ro" \
	  -v "$(CURDIR)/tests/eval:/app/tests/eval:ro" \
	  -e PYTHONPATH=/app/src -e PYTHONDONTWRITEBYTECODE=1 \
	  eval-worker python scripts/eval.py apartados

##@ Entorno local (docker compose)

env: ## Materializa .env desde secrets/$(ENV).env (ENV=dev por defecto)
	$(UV) run --extra $(EXTRAS) python scripts/env.py materialize --env $(ENV)

env-edit: ## Edita el fichero cifrado del entorno (ENV=dev por defecto)
	$(UV) run --extra $(EXTRAS) python scripts/env.py edit --env $(ENV)

env-check: ## Invariantes de los ficheros de entorno (no necesita la llave)
	$(UV) run --extra $(EXTRAS) python scripts/env.py check --all

env-reencrypt: ## Recifra secrets/$(ENV).env con el encrypted_regex de .sops.yaml
	$(UV) run --extra $(EXTRAS) python scripts/env.py reencrypt --env $(ENV)

# `claude-runner` arranca con el perfil `agent-review-claude-runner` (ADR-0040). En
# un host con AppArmor, Docker no arranca el contenedor si no esta cargado. Sin
# AppArmor no hace nada.
apparmor: ## Instala y carga el perfil AppArmor de claude-runner desde un contenedor
	scripts/apparmor-claude-runner.sh

twg-credentials: ## Copia tu sesion twg al fichero cifrado (solo desarrollo)
	scripts/sync-twg-credentials.sh

reset: env ## Borra las reviews y conserva la configuracion (pide confirmacion)
	COMPOSE="$(COMPOSE)" $(UV) run --extra $(EXTRAS) python scripts/up.py reset

# Desde un contenedor, sin contraseña. `data/postgres` sigue siendo del uid 70 (051 D7).
permisos: ## Devuelve a tu usuario lo que es de root en var/ y data/ (salvo data/postgres)
	COMPOSE="$(COMPOSE)" $(UV) run --extra $(EXTRAS) python scripts/up.py permisos

ps: ## Estado de los servicios
	$(COMPOSE) ps

# Smoke Nivel 2 real: deposita el artefacto del CI y espera la review en el PR.
smoke: ## Smoke Nivel 2 contra un PR real (PR=<id> [PIPELINE=<id>])
	scripts/smoke-nivel2.sh $(PR) $(PIPELINE)

##@ Utilidades

help: ## Las órdenes del día a día (`make help-all` para todas)
	@awk 'BEGIN {FS = ":.*##! "} /^[a-zA-Z_-]+:.*##! / {printf "  \033[36m%-8s\033[0m %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@printf "\nPrimera vez o tras cambiar algo: make up. Todas las ordenes: make help-all\n"

help-all: ## Todas las órdenes, por grupos
	@awk 'BEGIN {FS = ":.*##!? "} /^[a-zA-Z_-]+:.*##!? / {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2} /^##@/ {printf "\n\033[1m%s\033[0m\n", substr($$0, 5)}' $(MAKEFILE_LIST)

clean: ## Borra caches (pytest, ruff, mypy, __pycache__)
	rm -rf .pytest_cache .ruff_cache .mypy_cache
	find src tests scripts -type d -name __pycache__ -prune -exec rm -rf {} +
