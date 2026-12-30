from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
import yaml

from agent_review.stack_file import FIELDS

_ROOT = Path(__file__).resolve().parents[1]
_COMPOSE = _ROOT / "docker-compose.yml"
# Fichero versionado de desarrollo (035); los NOMBRES no van cifrados.
_ENV_VERSIONADO = _ROOT / "secrets" / "dev.env"


def _compose() -> dict:
    return yaml.safe_load(_COMPOSE.read_text(encoding="utf-8"))


def test_compose_es_yaml_valido_con_servicios_esperados() -> None:
    services = _compose()["services"]
    for name in ("api", "worker", "fix-worker", "postgres", "redis", "sandbox-runner"):
        assert name in services, f"falta el servicio {name}"


def test_el_worker_de_fixes_no_monta_socket_ni_publica_puertos() -> None:
    """Fase 3-E7: el fix-worker vive aislado; no crea contenedores ni publica."""
    service = _compose()["services"]["fix-worker"]
    volumes = service.get("volumes", [])
    assert not any("docker.sock" in str(volume) for volume in volumes)
    assert "ports" not in service, "el fix-worker no expone nada al host"


def test_el_worker_de_fixes_no_tiene_credenciales_de_vcs_ni_postgres() -> None:
    """Frontera de seguridad: solo Redis + token del runner; nunca publica.

    Sin `env_file`: el `.env` del despliegue lleva todos los secretos, y bastaria
    con heredarlo para que un fix-worker comprometido tuviera la pluma del PR.
    """
    service = _compose()["services"]["fix-worker"]
    assert "env_file" not in service, "el fix-worker no hereda el .env entero"
    env = service.get("environment", {})
    for secret in (
        "GITHUB_TOKEN",
        "TWG_BBC_TOKEN",
        "TWG_TOKEN",
        "REVIEWS_DECISION_TOKEN",
        "TOOLING_WEBHOOK_SECRET",
        "LLM_API_KEY",
        "SANDBOX_GIT_TOKEN",
        "SANDBOX_REGISTRY_TOKEN",
        "DATABASE_URL",
        "POSTGRES_PASSWORD",
    ):
        assert secret not in env, f"el fix-worker no debe recibir {secret}"
    assert "SANDBOX_RUNNER_TOKEN" in env, "necesita el token compartido con el runner"


def test_el_worker_no_monta_ningun_socket_de_docker() -> None:
    """Criterio 7: un worker comprometido no puede crear contenedores."""
    worker = _compose()["services"]["worker"]
    volumes = worker.get("volumes", [])
    assert not any("docker.sock" in str(volume) for volume in volumes)
    assert not any(str(volume).endswith("docker.sock") for volume in volumes)


def test_el_runner_no_publica_puertos() -> None:
    """El runner solo es alcanzable por el worker en la red interna de compose."""
    runner = _compose()["services"]["sandbox-runner"]
    assert "ports" not in runner, "el runner no debe exponer puertos al host"


def test_ningun_servicio_de_python_monta_config_ni_lee_sus_yaml() -> None:
    """040 D10: política, modelos y perfil son diales; `config/` ya no se monta.

    El runner y el worker de fixes no leen la base de datos: el perfil les llega en
    cada petición. Solo el gateway monta su propio fichero.
    """
    retired = {"AUTONOMY_CONFIG", "MODELS_CONFIG", "REPO_PROFILE_CONFIG", "LLM_MODEL"}
    for name, service in _compose()["services"].items():
        volumes = [str(v) for v in service.get("volumes", []) or []]
        if name != "nan-gateway":
            assert not [v for v in volumes if v.startswith("./config")], name
        env = service.get("environment", {}) or {}
        keys = set(env) if isinstance(env, dict) else {str(item).split("=", 1)[0] for item in env}
        assert not keys & retired, f"{name}: {sorted(keys & retired)}"


def test_los_secretos_del_sandbox_estan_en_el_fichero_versionado() -> None:
    text = _ENV_VERSIONADO.read_text(encoding="utf-8")
    for key in ("SANDBOX_GIT_TOKEN", "SANDBOX_REGISTRY_TOKEN", "SANDBOX_RUNNER_TOKEN"):
        assert f"{key}=" in text, f"falta {key} en secrets/dev.env"


def test_el_servicio_web_es_el_panel() -> None:
    web = _compose()["services"]["web"]
    assert web["command"] == "python -m agent_review.web.main"


def test_make_up_solo_levanta_el_plano_de_control() -> None:
    """050: sin perfil, Compose levanta el escritorio y lo que necesita.

    El resto lleva el perfil `stack` y lo arranca el escritorio.
    """
    services = _compose()["services"]
    plano = {"escritorio", "web", "postgres", "redis", "stack-status"}
    con_perfil = {name for name, service in services.items() if service.get("profiles")}
    assert con_perfil == set(services) - plano
    for name in sorted(con_perfil):
        assert services[name]["profiles"] == ["stack"], name
    for name in plano:
        assert "profiles" not in services[name], name
    postgres = services["postgres"]
    assert postgres["volumes"] == ["./data/postgres:/var/lib/postgresql/data"]
    assert "pg_data" not in _compose().get("volumes", {})
    # La carpeta, no el fichero (051 D4): un bind de un fichero que falta crea
    # una carpeta de root en su lugar.
    assert services["web"]["volumes"][-1] == "./data:/var/desk"
    assert not any(v.startswith("./data/stack.env") for v in services["web"]["volumes"])
    for name in ("api", "worker", "sandbox-runner"):
        assert services[name]["env_file"] == "data/stack.env"


def test_el_web_depende_de_redis_y_postgres_y_esta_en_la_red() -> None:
    web = _compose()["services"]["web"]
    assert "redis" in web.get("depends_on", {})
    assert "postgres" in web.get("depends_on", {})
    assert "reviews" in web.get("networks", [])


def test_el_web_no_hereda_el_env_entero_ni_credenciales() -> None:
    """019 §5.8: el panel solo lee estado; no recibe credencial de VCS ni clave del LLM."""
    web = _compose()["services"]["web"]
    assert "env_file" not in web, "el panel no puede heredar el .env entero"
    env = web.get("environment", {})
    for secret in (
        "TWG_BBC_TOKEN",
        "TWG_TOKEN",
        "GITHUB_TOKEN",
        "REVIEWS_DECISION_TOKEN",
        "TOOLING_WEBHOOK_SECRET",
        "LLM_API_KEY",
        "SANDBOX_GIT_TOKEN",
        "SANDBOX_RUNNER_TOKEN",
    ):
        assert secret not in env, f"el panel no debe recibir {secret}"
    assert "PANEL_SESSION_SECRET" not in env
    assert "DATABASE_URL" in env, "las cuentas viven en Postgres"


def test_el_socket_del_host_solo_lo_monta_quien_lista_contenedores() -> None:
    """ADR-0051: `web` no puede hablar con el demonio. El sandbox usa otro socket."""
    services = _compose()["services"]
    host = sorted(
        name
        for name, service in services.items()
        if any(
            str(volume).split(":", 1)[0] == "/var/run/docker.sock"
            for volume in service.get("volumes") or []
        )
    )
    assert host == ["stack-status"]
    status = services["stack-status"]
    assert "ports" not in status
    assert "env_file" not in status
    assert status["read_only"] is True
    # `.env` y `data/stack.env` son 0600 del usuario del host: sin esto, `config` falla.
    assert status["cap_drop"] == ["ALL"]
    # Las otras tres: git corre como el dueño del repo y hay que poder pararlo (089).
    # Sin DAC_OVERRIDE: con ella, git escribiría en `.git` como root.
    assert status["cap_add"] == ["DAC_READ_SEARCH", "SETUID", "SETGID", "KILL"]
    sock = next(
        volume for volume in status["volumes"] if str(volume).startswith("/var/run/docker.sock:")
    )
    assert not str(sock).endswith(":ro"), "reiniciar exige POST al demonio (ADR-0052)"
    web = services["web"]
    assert not any("docker.sock" in str(volume) for volume in web.get("volumes") or [])
    assert web["environment"]["STACK_STATUS_URL"] == "http://stack-status:8097"
    assert "stack-status" in web["depends_on"]
    assert status["networks"] == ["stack"]
    assert "stack" in web["networks"]
    assert "reviews" not in status["networks"]
    volumes = [str(item) for item in status["volumes"]]
    assert "${PWD}/.git:${PWD}/.git" in volumes
    assert "${PWD}/tests/eval/gold:${PWD}/tests/eval/gold" in volumes
    assert status["environment"]["SSH_AUTH_SOCK"] == "/ssh-agent"


def test_lo_que_monta_stack_status_del_home_no_crea_nada_en_el_host() -> None:
    """Un bind corto de un fichero que falta deja una carpeta de root en su lugar."""
    compose = _compose()
    status = compose["services"]["stack-status"]
    cortos = [item for item in status["volumes"] if isinstance(item, str)]
    assert not any("${HOME}" in item for item in cortos)
    largos = {item["source"]: item for item in status["volumes"] if isinstance(item, dict)}
    assert set(largos) == {"${HOME}/.gitconfig", "${HOME}/.ssh/known_hosts"}
    for item in largos.values():
        assert item["read_only"] is True
        assert item["bind"] == {"create_host_path": False}
    assert status["environment"]["GIT_CONFIG_GLOBAL"] == largos["${HOME}/.gitconfig"]["target"]
    # Sin agente, un volumen con nombre: nunca una carpeta del host.
    assert "${SSH_AUTH_SOCK:-ssh_agent_vacio}:/ssh-agent" in cortos
    assert "ssh_agent_vacio" in compose["volumes"]


def test_la_imagen_de_stack_status_lleva_ssh() -> None:
    texto = (_ROOT / "Dockerfile").read_text(encoding="utf-8")
    etapa = texto.split("FROM app AS stack-status", 1)[1].split("\nFROM ", 1)[0]
    assert "openssh-client" in etapa and "ssh -V" in etapa
    assert "libnss-wrapper" in etapa


def test_el_web_lee_el_bearer_de_la_consola_del_fichero() -> None:
    """El token no entra por environment: vive en data/stack.env (050)."""
    env = _compose()["services"]["web"].get("environment", {})
    assert env["SANDBOX_RUNNER_URL"] == "http://sandbox-runner:8099"
    assert "SANDBOX_CONSOLE_TOKEN" not in env
    assert "CLAUDE_CHECK_TOKEN" not in env
    assert env["STACK_ENV_FILE"] == "/var/desk/stack.env"


def test_el_panel_escucha_en_8090_dentro_de_la_red() -> None:
    """nginx y `make status` llaman a `web:8090`; `PANEL_PORT` solo mueve el del host."""
    web = _compose()["services"]["web"]
    assert web["environment"]["PANEL_PORT"] == "8090"
    assert web["ports"] == ["${PANEL_PORT:-8090}:8090"]
    nginx = (_ROOT / "escritorio" / "nginx.conf").read_text(encoding="utf-8")
    assert "proxy_set_header Host $http_host;" in nginx
    assert "$host;" not in nginx
    api = nginx.split("location /api/ {", 1)[1].split("location /config {", 1)[0]
    assert "proxy_buffering off;" in api
    assert "proxy_read_timeout 3600s;" in api


def test_el_escritorio_vuelve_a_resolver_web() -> None:
    """Recrear `web` le cambia la IP: nginx no puede quedarse con la del arranque."""
    nginx = (_ROOT / "escritorio" / "nginx.conf").read_text(encoding="utf-8")
    assert "resolver 127.0.0.11 valid=10s" in nginx
    assert "set $web http://web:8090;" in nginx
    assert "proxy_pass http://web" not in nginx
    assert nginx.count("proxy_pass $web;") == 4


def test_las_variables_del_panel_estan_en_el_fichero_versionado() -> None:
    text = _ENV_VERSIONADO.read_text(encoding="utf-8")
    for key in (
        "PANEL_PORT",
        "SANDBOX_CONSOLE_TOKEN",
    ):
        assert f"{key}=" in text, f"falta {key} en secrets/dev.env"


# --- La imagen: la app no lleva la interfaz -----------------------------------------


def _dockerfile() -> str:
    return (_ROOT / "Dockerfile").read_text(encoding="utf-8")


def test_la_imagen_de_la_app_no_construye_frontend_ni_lleva_node() -> None:
    """El escritorio se compila aparte. La imagen de `web` no lleva interfaz ni Node."""
    text = _dockerfile()
    assert "frontend/" not in text
    assert " AS panel" not in text
    assert "web/static" not in text
    etapas = [
        line.split(" AS ", 1)[1]
        for line in text.splitlines()
        if line.startswith("FROM ") and " AS " in line
    ]
    assert "escritorio-build" in etapas
    assert "node:" in text.split("FROM python", 1)[0]
    final = text.rsplit("FROM ", 1)[1].splitlines()[0]
    assert final.strip() == "app", "la etapa por defecto tiene que ser la de la app"
    despues = text.split("FROM python", 1)[1]
    assert "FROM node" not in despues, "node no puede estar por debajo de la app"
    ignored = (_ROOT / ".dockerignore").read_text(encoding="utf-8")
    assert "frontend/" not in ignored
    for path in ("escritorio/node_modules", "escritorio/dist"):
        assert path in ignored, f"{path} no puede entrar en el contexto de build"


def test_el_panel_no_recibe_diales_del_entorno() -> None:
    """039: los diales no van al entorno. 040 D7: la política tampoco es un fichero."""
    web = _compose()["services"]["web"]

    from agent_review.panel_config import catalog

    web_env = web.get("environment", {})
    assert "PANEL_CONFIG_LOCK" not in web_env, "el candado se retiró (040 D1)"
    assert "AUTONOMY_CONFIG" not in web_env
    # Un dial en el entorno de un servicio se ignoraría: solo engañaría a quien lee.
    dials = {item.name.upper() for item in catalog()} | {"CLAUDE_UPSTREAM"}
    for name, service in _compose()["services"].items():
        env = service.get("environment", {}) or {}
        keys = set(env) if isinstance(env, dict) else {str(item).split("=", 1)[0] for item in env}
        assert not keys & dials, f"{name} recibe diales del entorno: {sorted(keys & dials)}"


def test_el_gateway_esta_pineado_y_el_429_solo_se_reintenta_ahi() -> None:
    """032 Q1: tres reintentos del 429 dentro de la llamada; el resto, cero."""
    gateway = _compose()["services"]["nan-gateway"]
    assert gateway["image"] == "ghcr.io/berriai/litellm:v1.106.6"
    assert "ports" not in gateway
    assert "env_file" not in gateway
    assert "NET_ADMIN" not in str(gateway.get("cap_add", []))
    config = yaml.safe_load((_ROOT / "config" / "nan-gateway.yaml").read_text(encoding="utf-8"))
    policy = config["router_settings"]["retry_policy"]
    assert policy["RateLimitErrorRetries"] == 3
    assert config["router_settings"]["num_retries"] == 0
    for key, value in policy.items():
        if key != "RateLimitErrorRetries":
            assert value == 0, key


def test_el_egress_del_gateway_no_lo_puede_abrir_litellm() -> None:
    """032 G1: NET_ADMIN está en el sidecar, y la salida solo nombra al clúster."""
    services = _compose()["services"]
    egress = services["nan-gateway-egress"]
    assert egress["network_mode"] == "service:nan-gateway"
    assert egress["cap_drop"] == ["ALL"]
    assert egress["cap_add"] == ["NET_ADMIN"]
    assert "ports" not in egress
    assert "NAN_API_KEY" not in egress.get("environment", {})
    assert egress["build"]["target"] == "nan-egress"
    script_path = _ROOT / "scripts" / "nan-gateway-egress.sh"
    script = script_path.read_text(encoding="utf-8")
    subprocess.run(["sh", "-n", str(script_path)], check=True)
    assert "api.nan.builders" in script
    assert "-P OUTPUT DROP" in script
    assert "/etc/resolv.conf" in script
    # El orden de las reglas y la marca los prueban los tests de comportamiento
    # de abajo; aquí solo el contrato de Compose.
    for name in ("api", "worker", "sandbox-runner", "claude-runner"):
        env = services[name].get("environment", {})
        assert env.get("NAN_API_KEY", "") == "", name
    assert "NAN_API_KEY" in services["nan-gateway"]["environment"]
    # La clave de LangSmith solo la usa el worker (079).
    for name in ("api", "sandbox-runner"):
        assert services[name]["environment"].get("LANGSMITH_API_KEY") == "", name


def test_el_runner_no_espera_al_gateway() -> None:
    """Anthropic no depende del clúster. El destino lo manda el worker en cada pasada."""
    runner = _compose()["services"]["claude-runner"]
    assert "nan-gateway" not in runner.get("depends_on", {})


_EGRESS = _ROOT / "scripts" / "nan-gateway-egress.sh"
_ENTRYPOINT = _ROOT / "scripts" / "nan-gateway-entrypoint.sh"
_TOKEN = _ROOT / "scripts" / "ensure-gateway-token.sh"

# Registra cada llamada y si la marca ya existía en ese momento.
_LOGGER = """#!/bin/sh
if [ -e "$NAN_EGRESS_DIR/ready" ]; then state=listo; else state=cerrado; fi
echo "$state $(basename "$0") $*" >> "$STUB_LOG"
"""

_GETENT = """#!/bin/sh
[ -n "${GETENT_EMPTY:-}" ] && exit 2
case $1 in
  ahostsv4) echo "203.0.113.5     STREAM api.nan.builders" ;;
  ahostsv6) echo "2001:db8::5     STREAM api.nan.builders" ;;
esac
"""


def _stubs(tmp_path: Path) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in {
        "iptables": _LOGGER,
        "ip6tables": _LOGGER,
        "getent": _GETENT,
        # El bucle del sidecar no termina: el primer `sleep` corta el script.
        "sleep": "#!/bin/sh\nexit 7\n",
    }.items():
        path = bin_dir / name
        path.write_text(body, encoding="utf-8")
        path.chmod(0o755)
    return bin_dir


def _run_egress(
    tmp_path: Path, resolv_text: str = "nameserver 127.0.0.11\n", **env: str
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    bin_dir = _stubs(tmp_path)
    resolv = tmp_path / "resolv.conf"
    resolv.write_text(resolv_text, encoding="utf-8")
    log = tmp_path / "calls.log"
    log.touch()
    result = subprocess.run(
        ["sh", str(_EGRESS)],
        env={
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "NAN_EGRESS_DIR": str(tmp_path / "egress"),
            "NAN_EGRESS_RESOLV": str(resolv),
            "STUB_LOG": str(log),
            **env,
        },
        capture_output=True,
        text=True,
        timeout=30,
    )
    return result, log.read_text(encoding="utf-8").splitlines()


def test_el_sidecar_cierra_antes_de_marcar_y_solo_abre_el_443(tmp_path: Path) -> None:
    """032 G1: DROP antes de la marca, la marca nombra el netns, nada más que el 443."""
    egress_dir = tmp_path / "egress"
    egress_dir.mkdir()
    # Marca de un arranque anterior: no puede sobrevivir.
    (egress_dir / "ready").write_text("ok\n", encoding="utf-8")
    result, calls = _run_egress(tmp_path)
    assert result.returncode == 7, result.stderr
    assert "cerrado iptables -P OUTPUT DROP" in calls
    # Todo se aplica con la marca ausente: la vieja se borra antes.
    assert all(call.startswith("cerrado ") for call in calls), calls
    accepts = [call for call in calls if "-p tcp -d" in call and "--dport 443" in call]
    assert "cerrado iptables -A NAN_EGRESS_B -p tcp -d 203.0.113.5 --dport 443 -j ACCEPT" in accepts
    # El salto cambia a la cadena llena después de llenarla, nunca antes.
    llenar = calls.index(accepts[0])
    saltar = calls.index("cerrado iptables -R OUTPUT 1 -j NAN_EGRESS_B")
    assert llenar < saltar
    assert all("--dport 443 -j ACCEPT" in call for call in accepts)
    dns = [call for call in calls if "--dport 53" in call]
    assert dns and all("-d 127.0.0.11" in call for call in dns)
    marca = (egress_dir / "ready").read_text(encoding="utf-8").strip()
    assert marca == os.readlink("/proc/self/ns/net")


# Lo que escribe Docker cuando el daemon fija `dns` (daemon.json): el resolver
# interno reenvía a esos servidores desde el netns del contenedor.
_RESOLV_DOCKER = """# Generated by Docker Engine.
nameserver 127.0.0.11
options edns0 trust-ad ndots:0

# Based on host file: '/etc/resolv.conf' (internal resolver)
# ExtServers: [8.8.8.8 host(127.0.0.53) 2001:4860:4860::8888]
# Overrides: [nameservers]
"""


def test_el_sidecar_deja_salir_el_reenvio_del_resolver_de_docker(tmp_path: Path) -> None:
    """Sin el 53 hacia ExtServers, el reenvío se cae y api.nan.builders no resuelve."""
    result, calls = _run_egress(tmp_path, resolv_text=_RESOLV_DOCKER)
    assert result.returncode == 7, result.stderr
    dns = [call for call in calls if "--dport 53" in call]
    for proto in ("udp", "tcp"):
        assert f"cerrado iptables -A OUTPUT -p {proto} -d 8.8.8.8 --dport 53 -j ACCEPT" in dns
    # `host(...)` lo reenvía Docker desde el netns del host: no se abre aquí.
    assert not any("127.0.0.53" in call for call in calls)
    # Solo el 53: un servidor del reenvío no abre ningún otro puerto.
    assert not any("8.8.8.8" in call and "--dport 53" not in call for call in calls)
    # Todo antes de pedir la resolución que necesita el reenvío.
    assert all(call.startswith("cerrado ") for call in calls), calls


def test_sin_dns_el_sidecar_no_marca_ni_abre(tmp_path: Path) -> None:
    result, calls = _run_egress(tmp_path, GETENT_EMPTY="1")
    assert result.returncode == 7
    assert "cerrado iptables -P OUTPUT DROP" in calls
    assert not any("--dport 443" in call for call in calls)
    assert not (tmp_path / "egress" / "ready").exists()


def test_sin_dns_y_sin_netns_el_sidecar_sale_para_unirse_al_nuevo(tmp_path: Path) -> None:
    """El gateway se reinició mientras se reintentaba: este netns solo tiene `lo`."""
    netdev = tmp_path / "net_dev"
    netdev.write_text(
        "Inter-|   Receive\n face |bytes\n    lo:   12476     202    0    0\n",
        encoding="utf-8",
    )
    result, _ = _run_egress(tmp_path, GETENT_EMPTY="1", NAN_EGRESS_NETDEV=str(netdev))
    # 1, no 7: sale antes de dormir en vez de reintentar para siempre.
    assert result.returncode == 1, result.stderr
    assert "el netns del gateway ya no existe" in result.stderr
    assert not (tmp_path / "egress" / "ready").exists()


def _run_entrypoint(
    tmp_path: Path, marca: str, nan_api_key: str = "sk-cluster"
) -> subprocess.CompletedProcess[str]:
    egress_dir = tmp_path / "egress"
    egress_dir.mkdir()
    (egress_dir / "ready").write_text(marca + "\n", encoding="utf-8")
    fake = tmp_path / "docker" / "prod_entrypoint.sh"
    fake.parent.mkdir()
    fake.write_text('#!/bin/sh\necho "litellm $*"\n', encoding="utf-8")
    fake.chmod(0o755)
    return subprocess.run(
        ["sh", str(_ENTRYPOINT), "--port", "4000"],
        cwd=tmp_path,
        env={
            "PATH": os.environ["PATH"],
            "NAN_EGRESS_DIR": str(egress_dir),
            "NAN_EGRESS_WAIT_TRIES": "2",
            "LITELLM_MASTER_KEY": "sk-test",
            "NAN_API_KEY": nan_api_key,
        },
        capture_output=True,
        text=True,
        timeout=30,
    )


def test_el_gateway_arranca_con_la_marca_de_su_netns(tmp_path: Path) -> None:
    result = _run_entrypoint(tmp_path, os.readlink("/proc/self/ns/net"))
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "litellm --port 4000"


@pytest.mark.parametrize("marca", ["ok", "net:[1]"])
def test_una_marca_de_otro_arranque_no_abre_el_gateway(tmp_path: Path, marca: str) -> None:
    """Un reinicio del gateway trae otro netns: la marca vieja del volumen no vale."""
    result = _run_entrypoint(tmp_path, marca)
    assert result.returncode == 1
    assert "litellm" not in result.stdout


def test_sin_clave_del_cluster_el_gateway_no_arranca(tmp_path: Path) -> None:
    """Un gateway sin clave daría health y mandaría cada review a la DLQ."""
    result = _run_entrypoint(tmp_path, os.readlink("/proc/self/ns/net"), nan_api_key="")
    assert result.returncode == 1
    assert "litellm" not in result.stdout


def test_el_token_del_gateway_se_crea_una_vez(tmp_path: Path) -> None:
    token = tmp_path / "gateway" / "token"
    env = {"PATH": os.environ["PATH"], "GATEWAY_TOKEN_FILE": str(token)}
    subprocess.run(["sh", str(_TOKEN)], env=env, check=True, timeout=30)
    first = token.read_text(encoding="utf-8")
    assert first.startswith("sk-") and len(first.strip()) > 20
    # El hijo del CLI no es root: no puede leerlo aunque el volumen esté montado.
    assert token.stat().st_mode & 0o777 == 0o600
    subprocess.run(["sh", str(_TOKEN)], env=env, check=True, timeout=30)
    assert token.read_text(encoding="utf-8") == first


def test_los_modelos_del_cluster_son_los_mismos_en_los_tres_sitios() -> None:
    """Settings, el gateway y el escritorio nombran los mismos modelos.

    Añadir uno es tocar los tres: este test dice cuál falta.
    """
    import re

    from agent_review.settings import CLUSTER_MODELS

    config = yaml.safe_load((_ROOT / "config" / "nan-gateway.yaml").read_text(encoding="utf-8"))
    gateway = {item["model_name"] for item in config["model_list"]}
    # El escritorio los ofrece en el desplegable de `claude_model`.
    choices = (_ROOT / "escritorio" / "src" / "config" / "choices.ts").read_text(encoding="utf-8")
    found = re.search(r"const known = \[([^\]]*)\]", choices)
    assert found is not None, "choices.ts no declara los modelos conocidos del CLI"
    panel = set(re.findall(r"'([^']+)'", found.group(1))) - {"claude"}
    assert gateway == set(CLUSTER_MODELS)
    assert panel == set(CLUSTER_MODELS)


def test_el_eval_worker_tiene_su_cola_y_no_escribe_el_gold_set() -> None:
    """083 D3 y D6: proceso propio; el gold set montado en solo lectura."""
    services = _compose()["services"]
    service = services["eval-worker"]
    assert service["command"] == "python -m agent_review.evalworker.main"
    assert service["profiles"] == ["stack"]
    assert "ports" not in service
    assert "/tmp/reviews-eval-worker-heartbeat" in " ".join(service["healthcheck"]["test"])
    for name in ("web", "worker", "eval-worker"):
        assert "./tests/eval:/app/tests/eval:ro" in services[name]["volumes"], name
    assert "./tests/eval/gold:/app/tests/eval/gold" in services["web"]["volumes"]
    assert "./tests/eval/gold:/app/tests/eval/gold" not in services["worker"]["volumes"]
    assert "./tests/eval/gold:/app/tests/eval/gold" not in services["eval-worker"]["volumes"]
    for name in ("api", "fix-worker", "sandbox-runner"):
        volumes = services[name].get("volumes", [])
        assert not any("tests/eval" in str(item) for item in volumes), name


def test_el_eval_worker_solo_recibe_la_clave_del_modelo() -> None:
    """Lee data/stack.env para LLM_API_KEY; cualquier otro secreto del fichero llega vacío."""
    env = _compose()["services"]["eval-worker"]["environment"]
    secretos = {field.name for field in FIELDS if field.secret} - {"LLM_API_KEY"}
    assert secretos, "stack_file no declara secretos"
    for name in sorted(secretos):
        assert env.get(name) == "", name
    assert "LLM_API_KEY" not in env


# --- El analista (090) --------------------------------------------------------------

_ANALISTA = ("analista-gateway-token", "analista-gateway", "analista", "analista-egress")
_ANALISTA_EGRESS = _ROOT / "scripts" / "analista-egress.sh"


def test_los_servicios_del_analista_no_tocan_el_host() -> None:
    """D1: el contenedor es el límite. Sin puertos, sin socket y sin el repo del host."""
    services = _compose()["services"]
    for name in _ANALISTA:
        service = services[name]
        assert service["profiles"] == ["stack"], name
        assert "ports" not in service, name
        assert "env_file" not in service, name
        assert "privileged" not in service, name
        binds = [str(v) for v in service["volumes"] if str(v).startswith((".", "/", "$", "~"))]
        # El único bind es el script que crea la clave, en solo lectura.
        esperado = (
            ["./scripts/ensure-gateway-token.sh:/ensure-gateway-token.sh:ro"]
            if name == "analista-gateway-token"
            else []
        )
        assert binds == esperado, name


def test_el_analista_no_recibe_la_clave_del_proveedor() -> None:
    """D2: la pone la pasarela. En el contenedor de Claude no está ni para root."""
    services = _compose()["services"]
    env = services["analista"]["environment"]
    secretos = {field.name for field in FIELDS if field.secret} - {"ANALYST_GITHUB_TOKEN"}
    assert {"LLM_API_KEY", "NAN_API_KEY", "GITHUB_TOKEN"} <= secretos
    assert not set(env) & secretos
    assert env["ANALYST_GITHUB_TOKEN"] == "${ANALYST_GITHUB_TOKEN:-}"
    assert set(services["analista-gateway"]["environment"]) == {
        "LLM_API_KEY",
        "ANALYST_GATEWAY_TOKEN_FILE",
    }


def test_solo_el_analista_recibe_su_token_de_github() -> None:
    """D3. Quien hereda data/stack.env entero lo recibe vacío; el resto, ni lo nombra."""
    for name, service in _compose()["services"].items():
        if name == "analista":
            continue
        env = service.get("environment", {}) or {}
        if "env_file" in service:
            assert env.get("ANALYST_GITHUB_TOKEN") == "", name
        else:
            assert "ANALYST_GITHUB_TOKEN" not in env, name


def test_el_analista_solo_tiene_las_capacidades_de_bajar_de_usuario() -> None:
    services = _compose()["services"]
    analista = services["analista"]
    assert analista["cap_drop"] == ["ALL"]
    assert analista["cap_add"] == ["SETUID", "SETGID", "CHOWN", "KILL"]
    assert analista["init"] is True
    assert analista["build"]["target"] == "analista"
    assert "/tmp/reviews-analista-heartbeat" in " ".join(analista["healthcheck"]["test"])
    # Sin esto, un binario setuid de la imagen devolvería a Claude a root.
    for name in ("analista", "analista-gateway", "analista-egress"):
        assert services[name]["security_opt"] == ["no-new-privileges:true"], name
        assert services[name]["cap_drop"] == ["ALL"], name


def test_solo_el_sidecar_del_analista_puede_cambiar_su_red() -> None:
    services = _compose()["services"]
    con_net_admin = [n for n in _ANALISTA if "NET_ADMIN" in services[n].get("cap_add", [])]
    assert con_net_admin == ["analista-egress"]
    egress = services["analista-egress"]
    assert egress["cap_add"] == ["NET_ADMIN"]
    assert egress["network_mode"] == "service:analista"
    assert egress["build"]["target"] == "analista-egress"
    assert "environment" not in egress
    assert egress["volumes"] == ["analista_egress:/run/egress"]
    assert "analista_egress:/run/egress:ro" in services["analista"]["volumes"]


def test_la_marca_del_analista_no_sobrevive_en_disco() -> None:
    """El núcleo reutiliza el número del netns: una marca vieja podría valer para otro."""
    volume = _compose()["volumes"]["analista_egress"]
    assert volume["driver_opts"]["type"] == "tmpfs"


def test_lo_que_lee_el_analista_esta_montado() -> None:
    """Compose, `analyst/config.py` y el script nombran las mismas rutas y el mismo puerto."""
    from agent_review.analyst.config import load_config

    services = _compose()["services"]
    analista = services["analista"]
    config = load_config(analista["environment"])
    montajes = {str(v).split(":")[1]: str(v) for v in analista["volumes"]}
    assert montajes[str(config.root)] == "analista_data:/var/analista"
    assert montajes[str(config.session_path.parent)].endswith(":ro")
    assert montajes[str(Path(config.egress_ready_file).parent)].endswith(":ro")
    token = config.gateway_token_file
    assert montajes[str(token.parent)] == "analista_gateway_token:/run/analista-gateway:ro"
    assert services["analista-gateway"]["environment"]["ANALYST_GATEWAY_TOKEN_FILE"] == str(token)
    creador = services["analista-gateway-token"]
    assert creador["environment"]["GATEWAY_TOKEN_FILE"] == str(token)
    # Volumen propio: la clave del nan-gateway abre el clúster entero.
    assert not any(str(v).startswith("gateway_token:") for v in creador["volumes"])
    assert config.gateway_url == f"http://analista-gateway:{config.gateway_port}"
    script = _ANALISTA_EGRESS.read_text(encoding="utf-8")
    assert f"\nPORT={config.gateway_port}\n" in script
    assert "\nHOST=analista-gateway\n" in script


def test_la_imagen_del_analista_fija_el_uid_y_las_versiones() -> None:
    from agent_review.analyst.layout import CLAUDE_USER

    etapa = _dockerfile().split("FROM claude-runner AS analista\n", 1)[1].split("\nFROM ", 1)[0]
    script = _ANALISTA_EGRESS.read_text(encoding="utf-8")
    # La regla de red va por uid: si la imagen usa otro, Claude queda suelto.
    assert "useradd --uid 10001 " in etapa
    assert f"--shell /bin/bash {CLAUDE_USER} " in etapa
    assert "\nCLAUDE_UID=${EGRESS_UID:-10001}\n" in script
    copias = [linea for linea in etapa.splitlines() if linea.startswith("COPY --from=")]
    assert copias
    assert all("@sha256:" in linea for linea in copias)


# Registra cada orden y si la marca ya existía. `-C` dice que el salto no está.
_ANALISTA_LOGGER = """#!/bin/sh
if [ -e "$ANALISTA_EGRESS_DIR/ready" ]; then state=listo; else state=cerrado; fi
name=$(basename "$0")
case $name in
  *-restore)
    [ -n "${RESTORE_FAILS:-}" ] && exit 4
    while read -r line; do echo "$state $name $line" >> "$STUB_LOG"; done ;;
  *) echo "$state $name $*" >> "$STUB_LOG"
     [ "$1" = -C ] && exit "${HOOK_MISSING:-1}" ;;
esac
exit 0
"""

_ANALISTA_GETENT = """#!/bin/sh
case ${GETENT:-ambas}-$1 in
  ambas-ahostsv4) echo "172.20.0.9     STREAM $2" ;;
  ambas-ahostsv6 | solo6-ahostsv6) echo "fd00::9     STREAM $2" ;;
  *) exit 2 ;;
esac
"""

_ANALISTA_IP = """#!/bin/sh
case $1 in
  -4) echo "default via 203.0.113.1 dev eth0"; echo "203.0.113.0/24 dev eth0 scope link" ;;
  -6) echo "2001:db8:5::/64 dev eth0" ;;
esac
"""


def _run_analista_egress(
    tmp_path: Path, resolv_text: str = "nameserver 127.0.0.11\n", **env: str
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    logger = dict.fromkeys(
        ("iptables", "iptables-restore", "ip6tables", "ip6tables-restore"), _ANALISTA_LOGGER
    )
    # El bucle del sidecar no termina: el primer `sleep` corta el script.
    otros = {"getent": _ANALISTA_GETENT, "ip": _ANALISTA_IP, "sleep": "#!/bin/sh\nexit 7\n"}
    for name, body in {**logger, **otros}.items():
        path = bin_dir / name
        path.write_text(body, encoding="utf-8")
        path.chmod(0o755)
    resolv = tmp_path / "resolv.conf"
    resolv.write_text(resolv_text, encoding="utf-8")
    log = tmp_path / "calls.log"
    log.touch()
    result = subprocess.run(
        ["sh", str(_ANALISTA_EGRESS)],
        env={
            "PATH": f"{bin_dir}:{os.environ['PATH']}",
            "ANALISTA_EGRESS_DIR": str(tmp_path / "egress"),
            "ANALISTA_EGRESS_RESOLV": str(resolv),
            # Existe siempre: la prueba no depende de que este host tenga IPv6.
            "ANALISTA_EGRESS_IF_INET6": str(resolv),
            "STUB_LOG": str(log),
            **env,
        },
        capture_output=True,
        text=True,
        timeout=30,
    )
    return result, log.read_text(encoding="utf-8").splitlines()


def _ultima_cadena(calls: list[str], cmd: str) -> list[str]:
    """Las reglas que quedan: cada `*-restore` sustituye la cadena entera."""
    reglas = [c.split(f"{cmd} ", 1)[1] for c in calls if f" {cmd} " in c]
    inicio = max(i for i, regla in enumerate(reglas) if regla == "*filter")
    return reglas[inicio:]


def test_el_sidecar_del_analista_cierra_antes_de_marcar(tmp_path: Path) -> None:
    egress_dir = tmp_path / "egress"
    egress_dir.mkdir()
    # Marca de un arranque anterior: no puede sobrevivir.
    (egress_dir / "ready").write_text("ok\n", encoding="utf-8")
    result, calls = _run_analista_egress(tmp_path)
    assert result.returncode == 7, result.stderr
    # Todo se aplica con la marca ausente: la vieja se borra antes.
    assert all(call.startswith("cerrado ") for call in calls), calls
    marca = (egress_dir / "ready").read_text(encoding="utf-8").strip()
    assert marca == os.readlink("/proc/self/ns/net")
    salto = "-A OUTPUT ! -o lo -m owner --uid-owner 10001 -j ANALISTA"
    for cmd in ("iptables", "ip6tables"):
        assert f"cerrado {cmd} {salto}" in calls
        # El salto llega con la cadena ya llena, y es lo único que toca de OUTPUT.
        assert calls.index(f"cerrado {cmd}-restore COMMIT") < calls.index(f"cerrado {cmd} {salto}")
        directas = [c for c in calls if c.startswith(f"cerrado {cmd} ")]
        assert all(" -C OUTPUT " in c or c.endswith(salto) for c in directas), directas


def test_el_sidecar_del_analista_solo_deja_la_pasarela_e_internet(tmp_path: Path) -> None:
    _, calls = _run_analista_egress(tmp_path)
    v4 = _ultima_cadena(calls, "iptables-restore")
    v6 = _ultima_cadena(calls, "ip6tables-restore")
    assert [r for r in v4 if "ACCEPT" in r] == [
        "-A ANALISTA -p tcp -d 172.20.0.9 --dport 4100 -j ACCEPT"
    ]
    assert [r for r in v6 if "ACCEPT" in r] == [
        "-A ANALISTA -p tcp -d fd00::9 --dport 4100 -j ACCEPT"
    ]
    # Lo permitido va delante: detrás de un REJECT no contaría.
    assert "ACCEPT" in v4[2] and "ACCEPT" in v6[2]
    for red in (
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "100.64.0.0/10",
        "169.254.0.0/16",
        # La subred de Compose, aunque el demonio le dé un rango público.
        "203.0.113.0/24",
    ):
        assert f"-A ANALISTA -d {red} -j REJECT" in v4, red
    for red in ("fc00::/7", "fe80::/10", "::ffff:0:0/96", "64:ff9b::/96", "2001:db8:5::/64"):
        assert f"-A ANALISTA -d {red} -j REJECT" in v6, red
    # Internet queda abierto: la cadena no acaba en un cierre general.
    assert not any(r.endswith("ANALISTA -j REJECT") or "0.0.0.0/0" in r for r in v4 + v6)


def test_el_sidecar_del_analista_solo_abre_dns_si_no_es_loopback(tmp_path: Path) -> None:
    _, calls = _run_analista_egress(tmp_path, resolv_text="nameserver 10.0.0.53\n")
    dns = [r for r in _ultima_cadena(calls, "iptables-restore") if "--dport 53" in r]
    assert dns == [
        "-A ANALISTA -p udp -d 10.0.0.53 --dport 53 -j ACCEPT",
        "-A ANALISTA -p tcp -d 10.0.0.53 --dport 53 -j ACCEPT",
    ]


@pytest.mark.parametrize("getent", ["ninguna", "solo6"])
def test_sin_la_pasarela_el_analista_queda_cerrado_y_sin_marca(tmp_path: Path, getent: str) -> None:
    result, calls = _run_analista_egress(tmp_path, GETENT=getent)
    assert result.returncode == 7
    assert "-A ANALISTA -d 172.16.0.0/12 -j REJECT" in _ultima_cadena(calls, "iptables-restore")
    assert any("--uid-owner 10001 -j ANALISTA" in c for c in calls)
    assert not any("ACCEPT" in c for c in calls)
    assert not (tmp_path / "egress" / "ready").exists()


def test_si_la_regla_del_analista_no_entra_no_hay_marca(tmp_path: Path) -> None:
    result, _ = _run_analista_egress(tmp_path, RESTORE_FAILS="1")
    assert result.returncode not in (0, 7)
    assert not (tmp_path / "egress" / "ready").exists()


def test_reiniciar_el_sidecar_del_analista_no_repite_el_salto(tmp_path: Path) -> None:
    _, calls = _run_analista_egress(tmp_path, HOOK_MISSING="0")
    assert not any(" -A OUTPUT " in call for call in calls)


# --- El juez (090 AN14) -------------------------------------------------------------


def test_el_juez_no_recibe_ningun_secreto_ni_escribe_en_disco() -> None:
    juez = _compose()["services"]["juez"]
    assert set(juez["environment"]) == {
        "ENVIRONMENT",
        "DATABASE_URL",
        "ANALYST_ROOT",
        "ANALYST_GATEWAY_URL",
        "ANALYST_GATEWAY_TOKEN_FILE",
        "ANALYST_EGRESS_READY_FILE",
    }
    assert "env_file" not in juez and "ports" not in juez and "privileged" not in juez
    # Un apartado se escribe para medirlo: en memoria, nunca en un volumen.
    assert (juez["read_only"], juez["tmpfs"]) == (True, ["/tmp"])
    assert all(str(volume).endswith(":ro") for volume in juez["volumes"])
    assert juez["cap_drop"] == ["ALL"]
    assert juez["cap_add"] == ["SETUID", "SETGID", "CHOWN", "KILL"]
    assert juez["security_opt"] == ["no-new-privileges:true"]


def test_el_juez_lee_la_rama_que_comprueba_el_analista() -> None:
    from agent_review.analyst.config import load_config
    from agent_review.analyst.judge_main import HEARTBEAT_PATH

    services = _compose()["services"]
    juez, analista = services["juez"], services["analista"]
    config = load_config(juez["environment"])
    assert config.root == load_config(analista["environment"]).root
    montajes = {str(v).split(":")[1]: str(v) for v in juez["volumes"]}
    assert montajes[str(config.root)] == "analista_data:/var/analista:ro"
    assert str(config.gateway_token_file.parent) in montajes
    # Marca propia: la del analista habla de otro netns.
    assert montajes[str(Path(config.egress_ready_file).parent)] == "juez_egress:/run/egress:ro"
    assert _compose()["volumes"]["juez_egress"]["driver_opts"]["type"] == "tmpfs"
    assert HEARTBEAT_PATH in " ".join(juez["healthcheck"]["test"])


def test_la_red_del_hijo_del_juez_va_por_su_uid() -> None:
    from agent_review.analyst.judge_run import JUDGE_USER

    services = _compose()["services"]
    egress = services["juez-egress"]
    assert egress["network_mode"] == "service:juez"
    assert (egress["cap_drop"], egress["cap_add"]) == (["ALL"], ["NET_ADMIN"])
    assert egress["environment"]["EGRESS_ONLY_GATEWAY"] == "1"
    etapa = _dockerfile().split("FROM app AS juez\n", 1)[1].split("\nFROM ", 1)[0]
    assert f"useradd --uid {egress['environment']['EGRESS_UID']} " in etapa
    assert f"--shell /usr/sbin/nologin {JUDGE_USER} " in etapa
    # Las respuestas de los casos vistos van en la imagen: el hijo no las puede abrir.
    assert "chmod 0700 /app/tests/eval/gold" in etapa
    assert services["juez"]["build"]["target"] == "juez"


def test_al_hijo_del_juez_solo_le_queda_la_pasarela(tmp_path: Path) -> None:
    """Ni Internet ni DNS: tiene delante el código de un caso apartado."""
    _, calls = _run_analista_egress(
        tmp_path,
        resolv_text="nameserver 10.0.0.53\n",
        EGRESS_UID="10002",
        EGRESS_ONLY_GATEWAY="1",
    )
    for cmd, address in (("iptables", "172.20.0.9"), ("ip6tables", "fd00::9")):
        assert _ultima_cadena(calls, f"{cmd}-restore") == [
            "*filter",
            ":ANALISTA - [0:0]",
            f"-A ANALISTA -p tcp -d {address} --dport 4100 -j ACCEPT",
            "-A ANALISTA -j REJECT",
            "COMMIT",
        ]
        # Sin `! -o lo`: el DNS de Docker va por loopback.
        assert f"cerrado {cmd} -A OUTPUT -m owner --uid-owner 10002 -j ANALISTA" in calls


def test_sin_netns_el_sidecar_del_analista_sale(tmp_path: Path) -> None:
    netdev = tmp_path / "net_dev"
    netdev.write_text("Inter-|\n face |\n    lo:   1 1\n", encoding="utf-8")
    result, _ = _run_analista_egress(tmp_path, GETENT="ninguna", ANALISTA_EGRESS_NETDEV=str(netdev))
    assert result.returncode == 1
    assert "el netns del analista ya no existe" in result.stderr
