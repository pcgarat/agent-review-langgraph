"""Contrato de secretos declarado en el modelo (iniciativa 020, ADR-0022).

Dos guardas:

1. **Paridad.** `secrets_for` reproduce, escenario a escenario, el contrato que se
   escribia a mano antes del refactor. La referencia esta aqui congelada a proposito:
   si el refactor cambia un veredicto, el rojo senala la declaracion, no el contrato.
2. **Invariantes.** Todo campo con nombre de secreto declara su `Secret` (I1), y los
   nombres de proceso o condicion son cerrados (I3).
"""

from __future__ import annotations

import itertools
from pathlib import Path

import pytest
from documents import yaml_document

from agent_review.settings import (
    _EXTRA_BY_PROCESS,
    _FEATURES,
    PLACEHOLDER_VALUES,
    PROCESSES,
    Secret,
    Settings,
    _secret_of,
    is_missing,
    require_sandbox_runner_secrets,
    secret_declarations,
    secrets_for,
)

ROOT = Path(__file__).resolve().parents[1]


# 040 D9: los interruptores de integración son diales. El contrato ya no los mira:
# una integración se exige si el entorno trae alguno de sus secretos de terceros.
def _teams_present(settings: Settings) -> bool:
    return any(
        not is_missing(value)
        for value in (settings.teams_bot_id, settings.teams_bot_tenant_id, settings.teams_bot_token)
    )


def _sandbox_present(settings: Settings) -> bool:
    return not is_missing(settings.sandbox_git_token)


def _llm_present(settings: Settings) -> bool:
    # Los dos registros de los escenarios referencian `${LLM_API_KEY}` (040 D7, D9).
    return bool(settings.llm_api_key.strip())


def _old_insecure_secrets(settings: Settings) -> list[str]:
    """El contrato del worker tal como se escribia a mano antes del refactor."""
    insecure: list[str] = []
    if is_missing(settings.tooling_webhook_secret):
        insecure.append("TOOLING_WEBHOOK_SECRET")
    if is_missing(settings.reviews_decision_token):
        insecure.append("REVIEWS_DECISION_TOKEN")
    if settings.vcs_provider == "github":
        if is_missing(settings.github_token):
            insecure.append("GITHUB_TOKEN")
    elif is_missing(settings.twg_bbc_token):
        insecure.append("TWG_BBC_TOKEN")
    if _teams_present(settings) and not settings.teams_notices_key.strip():
        insecure.append("TEAMS_NOTICES_KEY")
    if _llm_present(settings):
        # 040 D7: el registro es siempre el dial; sus referencias son el contrato.
        from agent_review.models_config import env_for, load_models_config, unresolved_secrets

        try:
            config = load_models_config(settings.models_registry)
        except Exception:
            config = None
        if config is not None:
            insecure.extend(unresolved_secrets(config, env_for(settings)))
    if _sandbox_present(settings):
        if is_missing(settings.sandbox_runner_token):
            insecure.append("SANDBOX_RUNNER_TOKEN")
        if is_missing(settings.sandbox_git_token):
            insecure.append("SANDBOX_GIT_TOKEN")
    return insecure


def _old_worker_insecure_secrets(settings: Settings) -> list[str]:
    """El de la API más el runner: desde 036 D3 el worker monta siempre los dos motores."""
    insecure = _old_insecure_secrets(settings)
    if not settings.claude_runner_url.strip():
        insecure.append("CLAUDE_RUNNER_URL")
    if is_missing(settings.claude_runner_token):
        insecure.append("CLAUDE_RUNNER_TOKEN")
    return insecure


def _old_web_insecure_secrets(settings: Settings) -> list[str]:
    insecure: list[str] = []
    # 037 D7: el panel prueba el token de Claude antes de guardarlo. La sesión ya no
    # es un secreto (043).
    if is_missing(settings.claude_check_token):
        insecure.append("CLAUDE_CHECK_TOKEN")
    return insecure


def _old_fix_worker_insecure_secrets(settings: Settings) -> list[str]:
    insecure: list[str] = []
    if not settings.sandbox_runner_url.strip():
        insecure.append("SANDBOX_RUNNER_URL")
    if is_missing(settings.sandbox_runner_token):
        insecure.append("SANDBOX_RUNNER_TOKEN")
    return insecure


def _old_sandbox_runner_insecure_secrets(settings: Settings) -> list[str]:
    """Bearer propio siempre: `SANDBOX_ENABLED` no vive en este proceso."""
    if is_missing(settings.sandbox_runner_token):
        return ["SANDBOX_RUNNER_TOKEN"]
    return []


def _old_claude_runner_insecure_secrets(settings: Settings) -> list[str]:
    """Bearer siempre. El clon usa el token de VCS salvo override `CLAUDE_GIT_TOKEN`."""
    insecure: list[str] = []
    if is_missing(settings.claude_runner_token):
        insecure.append("CLAUDE_RUNNER_TOKEN")
    if is_missing(settings.claude_check_token):
        insecure.append("CLAUDE_CHECK_TOKEN")
    if settings.vcs_provider == "github":
        provider = settings.github_token
    else:
        provider = settings.twg_bbc_token
    if is_missing(settings.claude_git_token) and is_missing(provider):
        name = "GITHUB_TOKEN" if settings.vcs_provider == "github" else "TWG_BBC_TOKEN"
        insecure.append(name)
    return insecure


def _old_teams_bot_insecure_secrets(settings: Settings) -> list[str]:
    insecure: list[str] = []
    if not _teams_present(settings):
        return insecure
    if is_missing(settings.teams_bot_id):
        insecure.append("TEAMS_BOT_ID")
    if is_missing(settings.teams_bot_tenant_id):
        insecure.append("TEAMS_BOT_TENANT_ID")
    if is_missing(settings.teams_bot_token):
        insecure.append("TEAMS_BOT_TOKEN")
    if is_missing(settings.teams_bot_shared_secret):
        insecure.append("TEAMS_BOT_SHARED_SECRET")
    return insecure


_OLD = {
    "api": _old_insecure_secrets,
    "worker": _old_worker_insecure_secrets,
    "fix-worker": _old_fix_worker_insecure_secrets,
    "web": _old_web_insecure_secrets,
    "teams-bot": _old_teams_bot_insecure_secrets,
    "claude-runner": _old_claude_runner_insecure_secrets,
    "sandbox-runner": _old_sandbox_runner_insecure_secrets,
}


def _scenarios() -> list[Settings]:
    """El espacio del contrato: VCS x sandbox x panel x teams x LLM (48 casos).

    Desde 040 D9 cada integración «encendida» es una a medias: trae un secreto de
    terceros y le falta el resto, que el contrato tiene que exigir.
    """
    scenarios: list[Settings] = []
    for vcs, sandbox, panel, teams, llm in itertools.product(
        ("twg", "github"),
        (False, True),
        (False, True),
        (False, True),
        ("off", "registry", "propio"),
    ):
        overrides: dict[str, object] = {
            "environment": "production",
            "vcs_provider": vcs,
            "panel_enabled": panel,
        }
        if sandbox:
            overrides["sandbox_git_token"] = "git-real"
        if teams:
            overrides["teams_bot_id"] = "bot-real"
        # El LLM a medias: el registro referencia `${LLM_API_KEY}` y trae el valor
        # de ejemplo, que el contrato tiene que rechazar.
        if llm in {"registry", "propio"}:
            overrides["llm_api_key"] = "change-me"
        if llm == "propio":
            overrides["models_registry"] = yaml_document(
                ROOT / "tests" / "fixtures" / "models.yaml"
            )
        scenarios.append(Settings(_env_file=None, **overrides))
    return scenarios


@pytest.mark.parametrize("process", sorted(PROCESSES))
def test_secrets_for_reproduce_el_contrato_anterior(process: str) -> None:
    """Paridad exacta con las funciones a mano: un veredicto distinto es un fallo
    del refactor, no una mejora."""
    reference = _OLD[process]
    for settings in _scenarios():
        expected = sorted(reference(settings))
        actual = sorted(secrets_for(settings, process))
        assert actual == expected, (
            f"{process}: el contrato cambio\n"
            f"  antes: {expected}\n"
            f"  ahora: {actual}\n"
            f"  settings: vcs={settings.vcs_provider} sandbox={_sandbox_present(settings)} "
            f"panel={settings.panel_enabled} teams={_teams_present(settings)} "
            f"llm={_llm_present(settings)}"
        )


def test_el_placeholder_tiene_una_sola_definicion() -> None:
    """Criterio 1: los cuatro sets literales y las comparaciones a pelo desaparecen
    del codigo; solo queda la lista de `settings.py`."""
    hits = []
    for path in (ROOT / "src").rglob("*.py"):
        if path.name == "settings.py":
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("#") or stripped.startswith('"""'):
                continue  # los comentarios pueden citar el valor
            if '"changeme"' in stripped or '"change-me"' in stripped:
                hits.append(f"{path}: {stripped}")
    assert not hits, "quedan placeholders literales fuera de settings.py:\n" + "\n".join(hits)
    assert frozenset({"change-me", "changeme"}) == PLACEHOLDER_VALUES


def test_ningun_campo_secreto_sin_declaracion() -> None:
    """I1: un campo secreto nuevo sin `Secret` pone este test en rojo.

    El rojo puede aparecer en una rama que no toco nada del contrato: si sale de un
    commit anterior al ADR-0022 y anade un campo con nombre de secreto, su rama esta
    verde y la declaracion falta al integrar. Por eso el mensaje nombra el ADR y como
    declarar el campo, en vez de senalar solo el nombre.

    La excepcion real no necesita lista: `sandbox_runner_url` no termina en sufijo de
    secreto (es una URL) y por eso no lo mira este test; si algun campo futuro lo
    necesitara, su declaracion debe llevar `inventory_only` con el motivo.
    """
    undeclared = [
        name
        for name, field_info in Settings.model_fields.items()
        if (name.endswith(("_token", "_secret", "_password", "_api_key")))
        and _secret_of(field_info) is None
    ]
    assert undeclared == [], (
        f"campos secretos sin `Secret` en el metadata: {undeclared}.\n"
        "El contrato de secretos se deriva de `Settings` (ADR-0022, iniciativa 020):\n"
        "anade `Annotated[str, Secret(...)]` al campo, con `required_in` si solo lo\n"
        "exige algun proceso y `feature` si depende de una condicion (o\n"
        '`inventory_only="motivo"` si solo debe aparecer en el inventario).'
    )


def test_el_default_placeholder_obligue_a_declarar_el_campo() -> None:
    """Un default `change-me` es un secreto: tiene que estar declarado."""
    for name, field_info in Settings.model_fields.items():
        if isinstance(field_info.default, str) and field_info.default in PLACEHOLDER_VALUES:
            assert _secret_of(field_info) is not None, f"{name} lleva un placeholder sin declarar"


def test_procesos_y_features_son_cerrados() -> None:
    """I3: un nombre desconocido es un error al construir, no un secreto ignorado."""
    with pytest.raises(ValueError, match="procesos desconocidos"):
        Secret(origin="interno", required_in=frozenset({"api", "api2"}))
    with pytest.raises(ValueError, match="feature"):
        Secret(origin="interno", feature="inexistente")
    with pytest.raises(ValueError, match="expect"):
        Secret(origin="interno", expect="token")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="inventory_only"):
        Secret(origin="interno", feature="teams", inventory_only="motivo")


def test_un_secreto_sin_origen_no_se_puede_declarar() -> None:
    """037 D3: qué se prueba y qué se genera sale de `origin`; no tiene default."""
    with pytest.raises(TypeError, match="origin"):
        Secret(required_in=frozenset({"api"}))  # type: ignore[call-arg]
    with pytest.raises(ValueError, match="origin"):
        Secret(origin="externo")  # type: ignore[arg-type]


def test_los_origenes_declarados_son_los_esperados() -> None:
    """Las credenciales que emite otro sistema son `tercero`; los bearers, `interno`."""
    origenes = {n: s.origin for n, s in secret_declarations().items()}
    terceros = {n for n, o in origenes.items() if o == "tercero"}
    assert terceros == {
        "ANALYST_GITHUB_TOKEN",
        "CLAUDE_GIT_TOKEN",
        "TWG_BBC_TOKEN",
        "TWG_TOKEN",
        "GITHUB_TOKEN",
        "TEAMS_BOT_ID",
        "TEAMS_BOT_TENANT_ID",
        "TEAMS_BOT_TOKEN",
        "LANGSMITH_API_KEY",
        "SANDBOX_REGISTRY_TOKEN",
        "SANDBOX_GIT_TOKEN",
        "LLM_API_KEY",
    }
    assert "PANEL_SESSION_SECRET" not in origenes
    assert origenes["CLAUDE_RUNNER_TOKEN"] == "interno"


def test_secrets_for_rechaza_un_proceso_desconocido() -> None:
    """Un `process` fuera de `PROCESSES` falla en vez de devolver contrato vacio.

    Sin esto, un punto de arranque con el nombre mal escrito (`fix_worker`) pasaria
    produccion con cero comprobaciones y los tests en verde."""
    settings = Settings(_env_file=None, environment="production")
    with pytest.raises(ValueError, match="proceso desconocido"):
        secrets_for(settings, "fix_worker")


def test_toda_feature_de_la_tabla_la_declara_alguien() -> None:
    """Sin andamiaje muerto: cada clave de `_FEATURES` la usa un campo o un contrato
    extra por proceso (`_EXTRA_BY_PROCESS`). Una clave huerfana se borra, no se deja."""
    declared = {
        secret.feature
        for field_info in Settings.model_fields.values()
        if (secret := _secret_of(field_info)) is not None and secret.feature is not None
    }
    used = declared | {feature for features in _EXTRA_BY_PROCESS.values() for feature in features}
    assert used == set(_FEATURES), f"features sin declarar: {sorted(set(_FEATURES) - used)}"


def test_el_sandbox_runner_exige_su_bearer_aunque_el_flag_este_apagado() -> None:
    """El flag vive en api y worker. Este proceso ejecuta Docker igual."""
    apagado = Settings(
        _env_file=None,
        environment="production",
        sandbox_enabled=False,
        sandbox_runner_token="change-me",
    )
    assert secrets_for(apagado, "sandbox-runner") == ["SANDBOX_RUNNER_TOKEN"]
    assert "SANDBOX_RUNNER_TOKEN" not in secrets_for(apagado, "api")
    with pytest.raises(RuntimeError, match="SANDBOX_RUNNER_TOKEN"):
        require_sandbox_runner_secrets(apagado)
    require_sandbox_runner_secrets(
        Settings(_env_file=None, environment="development", sandbox_runner_token="change-me")
    )


def test_los_secretos_de_peticion_se_quedan_fuera_del_contrato() -> None:
    """Q2: el bearer de consola del runner es guarda de peticion y no forma parte del
    arranque, aunque se declare en el inventario (I1). La firma del webhook y el bearer
    del runner **si** se exigen al arrancar; no son la excepcion."""
    console = _secret_of(Settings.model_fields["sandbox_console_token"])
    assert console is not None
    assert console.inventory_only
    settings = Settings(_env_file=None, environment="production", sandbox_git_token="git-real")
    for process in ("api", "worker", "fix-worker"):
        assert "SANDBOX_CONSOLE_TOKEN" not in secrets_for(settings, process)


# --- Integraciones por presencia de secretos (040 D9) -----------------------------


def test_una_integracion_sin_secretos_no_se_exige_aunque_el_dial_este_encendido() -> None:
    """El interruptor es un dial: no cambia lo que exige el arranque."""
    encendido = Settings(
        _env_file=None,
        environment="production",
        teams_enabled=True,
        sandbox_enabled=True,
        llm_reviewer_enabled=True,
    )
    apagado = Settings(_env_file=None, environment="production")
    for process in sorted(PROCESSES):
        assert secrets_for(encendido, process) == secrets_for(apagado, process), process
    for name in ("TEAMS_BOT_ID", "SANDBOX_GIT_TOKEN", "LLM_API_KEY"):
        assert name not in secrets_for(encendido, "worker")
        assert name not in secrets_for(encendido, "teams-bot")


def test_una_integracion_a_medias_exige_el_resto() -> None:
    """Fail-closed: un secreto de Teams sin los demás tumba el arranque del bot."""
    a_medias = Settings(_env_file=None, environment="production", teams_bot_id="bot-real")
    faltan = secrets_for(a_medias, "teams-bot")
    assert {"TEAMS_BOT_TENANT_ID", "TEAMS_BOT_TOKEN", "TEAMS_BOT_SHARED_SECRET"} <= set(faltan)
    sandbox = Settings(_env_file=None, environment="production", sandbox_git_token="git-real")
    assert "SANDBOX_RUNNER_TOKEN" in secrets_for(sandbox, "worker")
    # El registro referencia `${LLM_API_KEY}`: un valor de ejemplo la declara a medias.
    llm = Settings(_env_file=None, environment="production", llm_api_key="change-me")
    assert any("LLM_API_KEY" in item for item in secrets_for(llm, "api"))


def test_lo_que_falta_por_integracion_es_lo_que_anuncia_el_worker() -> None:
    from agent_review.settings import integrations_status

    nada = integrations_status(Settings(_env_file=None, sandbox_runner_url=""))
    assert set(nada) == {
        "teams_enabled",
        "sandbox_enabled",
        "llm_reviewer_enabled",
        "langsmith_enabled",
    }
    assert nada["langsmith_enabled"] == ["LANGSMITH_API_KEY"]
    assert "TEAMS_BOT_ID" in nada["teams_enabled"]
    assert {"SANDBOX_GIT_TOKEN", "SANDBOX_RUNNER_TOKEN", "SANDBOX_RUNNER_URL"} <= set(
        nada["sandbox_enabled"]
    )
    assert nada["llm_reviewer_enabled"] == ["MODELS_API_KEY de nan (LLM_API_KEY)"]
    completo = integrations_status(
        Settings(
            _env_file=None,
            teams_bot_id="bot",
            teams_bot_tenant_id="tenant",
            teams_bot_token="token",
            teams_bot_shared_secret="compartido",
            sandbox_git_token="git",
            sandbox_runner_token="runner",
            sandbox_runner_url="http://sandbox-runner:8099",
            llm_api_key="sk-real",
            langsmith_api_key="lsv2_tr_real",
        )
    )
    assert completo == {
        "teams_enabled": [],
        "sandbox_enabled": [],
        "llm_reviewer_enabled": [],
        "langsmith_enabled": [],
    }
