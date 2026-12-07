"""Migraciones del almacén de diales (039 D2, D3).

Los casos con Postgres se saltan sin `PANEL_CONFIG_TEST_DATABASE_URL`, como los de
`test_config_store_postgres.py`. Cada uno borra las tablas antes de empezar: la
base de pruebas no debe ser la de desarrollo.
"""

from __future__ import annotations

import json
import os
import threading
from typing import Any

import pytest

from agent_review.migrations import (
    AUTONOMY_POLICY_SEED,
    MAX_AUTONOMY_ACTOR,
    MIGRATIONS,
    MODELS_REGISTRY_SEED,
    NODE_PROMPTS_SEED,
    OPERATION_ACTOR,
    OPERATION_VALUES,
    PARAMETER_VALUES,
    REPO_PROFILE_SEED,
    RUNTIME_VALUES,
    SEED_ACTOR,
    SEED_VALUES,
    apply_migrations,
    effective_max_autonomy,
    instructions_without_cap,
    lens_document,
    max_autonomy_document,
    operation_document,
    parameters_document,
    persona_briefs_document,
    reviewer_roles_document,
    runtime_document,
    seeded_document,
    with_document,
)
from agent_review.panel_config import apply_document, catalog, document_dials, document_for
from agent_review.settings import Settings

_URL = os.environ.get("PANEL_CONFIG_TEST_DATABASE_URL", "").strip()
_pg = pytest.mark.skipif(not _URL, reason="sin PANEL_CONFIG_TEST_DATABASE_URL")


# --- Sin base de datos -------------------------------------------------------------


# Versiones de todas las migraciones y revisiones que escriben (la 1 es el esquema).
_VERSIONS = [migration.version for migration in MIGRATIONS]
_SEEDS = len(_VERSIONS) - 1
# Diales documento y la migración que los siembra (040 D7).
_DOCUMENTS = {
    "autonomy_policy": (5, AUTONOMY_POLICY_SEED),
    "models_registry": (6, MODELS_REGISTRY_SEED),
    "repo_profile": (7, REPO_PROFILE_SEED),
    "node_prompts": (8, NODE_PROMPTS_SEED),
}


def test_las_semillas_no_pisan_lo_publicado() -> None:
    """Una clave ya guardada gana a la semilla, y una clave desconocida se queda."""
    published = {"review_engine": "claude", "log_level": "DEBUG", "nota": "no se borra"}
    for builder in (seeded_document, parameters_document, runtime_document, operation_document):
        document = builder(published)
        assert document["review_engine"] == "claude"
        assert document["log_level"] == "DEBUG"
        assert document["nota"] == "no se borra"


def test_la_siembra_cubre_el_catalogo_y_es_valida() -> None:
    names = {item.name for item in catalog()}
    migrated = operation_document(max_autonomy_document(seeded_document(None)))
    for name, (_version, seed) in _DOCUMENTS.items():
        migrated = with_document(name, seed)(migrated)
    migrated = instructions_without_cap(
        lens_document(
            runtime_document(
                parameters_document(persona_briefs_document(reviewer_roles_document(migrated)))
            )
        )
    )
    assert set(migrated) == names
    # `0002` siembra los escalares; cada dial documento, su propia migración.
    assert document_dials() == set(_DOCUMENTS)
    # Cada valor pasa la validación de su campo.
    Settings(_env_file=None, **migrated)


def test_operacion_trae_los_valores_del_entorno_de_desarrollo() -> None:
    """`0004` deja lo que `secrets/dev.env` decía el 2026-12-05 (040 D9)."""
    assert dict(OPERATION_VALUES) == {
        "teams_enabled": False,
        "sandbox_enabled": False,
        "fix_delivery": "diff",
        "max_fix_lines": 30,
        "decision_ttl_s": 604_800.0,
        "max_fix_attempts_job": 3,
        "checkpoint_retention_days": 30.0,
        "max_review_attempts": 3,
        "node_retry_max_attempts": 3,
        "node_retry_initial_interval_s": 0.5,
        "node_retry_backoff_factor": 2.0,
        "node_retry_max_interval_s": 8.0,
        "llm_reviewer_enabled": True,
    }
    # El perfil del repo también es de «Operación», pero lo siembra `0007`, y la
    # ventana del corrector, `0015`.
    names = {item.name for item in catalog() if item.section == "Operación"}
    assert set(OPERATION_VALUES) == names - set(_DOCUMENTS) - {"fixer_window_lines"}
    effective = apply_document(Settings(_env_file=None), operation_document(dict(SEED_VALUES)))
    assert effective.llm_reviewer_enabled is True
    assert effective.review_engine == "claude"


def test_los_parametros_traen_el_entorno_de_desarrollo_y_conservan_lo_publicado() -> None:
    sections = {"Entorno", "Repositorio", "Panel", "Teams", "Runner", "Sandbox", "Ingesta"}
    names = {item.name for item in catalog() if item.section in sections}
    assert set(PARAMETER_VALUES) | set(RUNTIME_VALUES) == names
    document = parameters_document({"bitbucket_workspace": "otro", "review_engine": "llm"})
    assert document["bitbucket_workspace"] == "otro"
    assert document["review_engine"] == "llm"
    assert document["progress_enabled"] is True
    Settings(_env_file=None, **parameters_document(None))


def test_operacion_conserva_lo_publicado() -> None:
    document = operation_document({"review_engine": "llm", "max_review_attempts": 7})
    assert document["review_engine"] == "llm"
    assert document["max_review_attempts"] == 7
    assert document["llm_reviewer_enabled"] is True


def test_las_migraciones_de_los_documentos_son_las_5_a_8() -> None:
    names = {migration.version: migration.name for migration in MIGRATIONS}
    assert names[5] == "politica_de_autonomia"
    assert names[6] == "registro_de_modelos"
    assert names[7] == "perfil_del_repo"
    assert names[8] == "instrucciones_por_nodo"
    assert names[9] == "personas_de_ce_code_review"
    assert names[10] == "conservar_claves_ausentes"
    assert names[11] == "persona_en_la_ficha"


def test_0008_no_lee_el_texto_vivo() -> None:
    import inspect

    from agent_review import migrations

    source = inspect.getsource(migrations)
    assert "factory_document(" not in source


def test_0009_sustituye_el_texto_compartido_y_conserva_una_edicion() -> None:
    from agent_review.migrations import _SHARED_REVIEWER_INSTRUCTIONS, _SHARED_REVIEWER_SYSTEM
    from agent_review.node_prompts import factory_document

    shared = {"system": _SHARED_REVIEWER_SYSTEM, "instructions": _SHARED_REVIEWER_INSTRUCTIONS}
    custom = {
        "system": "mira solo la seguridad",
        "instructions": 'Devuelve {"findings": []} como máximo {max_findings}.',
    }
    document = reviewer_roles_document(
        {"node_prompts": {"correctness": shared, "security": custom, "arch": shared}}
    )
    prompts = document["node_prompts"]
    assert isinstance(prompts, dict)
    # 0009 escribe la semilla congelada; la lente sale de `instructions` en 0015.
    seed = NODE_PROMPTS_SEED
    assert prompts["correctness"]["system"] == factory_document()["correctness"]["system"]
    assert prompts["correctness"]["instructions"] == seed["correctness"]["instructions"]
    assert "persona" not in prompts["correctness"]
    assert prompts["arch"]["system"] == seed["arch"]["system"]
    assert prompts["security"] == custom
    assert prompts["testing"]["instructions"] == seed["testing"]["instructions"]
    assert prompts["verifier"]["system"] == seed["verifier"]["system"]
    assert "persona" not in prompts["verifier"]
    assert document["llm_model_testing"] == ""
    assert "llm_model_correctness" not in document


def test_cada_documento_sembrado_pasa_su_validacion_de_publicar() -> None:
    """El contenido escrito en la migración se publicaría tal cual (040 D7)."""
    from agent_review.node_prompts import factory_document

    settings = Settings(_env_file=None)
    published = {name: seed for name, (_, seed) in _DOCUMENTS.items()}
    # `0008` no conoce `persona`. Lo que hoy se puede publicar es la fábrica.
    published["node_prompts"] = factory_document()
    form = {**{item.name: getattr(settings, item.name) for item in catalog()}, **published}
    document = document_for(settings, form, published=published)
    for name, (_, seed) in _DOCUMENTS.items():
        if name == "node_prompts":
            assert document[name] == factory_document()
            continue
        assert document[name] == json.loads(json.dumps(seed))
    # El de fábrica de cada dial es lo que siembra su migración. `node_prompts`
    # suma la persona, que se lee del fichero y no está en la semilla de `0008`.
    for name, (_, seed) in _DOCUMENTS.items():
        if name == "node_prompts":
            assert getattr(settings, name) == factory_document()
            continue
        assert getattr(settings, name) == seed
    assert "max_autonomy" not in AUTONOMY_POLICY_SEED


def test_una_migracion_de_documento_conserva_lo_publicado() -> None:
    build = with_document("repo_profile", REPO_PROFILE_SEED)
    published = {"llm_max_findings": 3}
    document = build(published)
    assert document["llm_max_findings"] == 3
    assert document["repo_profile"] == REPO_PROFILE_SEED
    # La semilla se copia: quien reciba el documento puede modificarlo.
    assert document["repo_profile"] is not REPO_PROFILE_SEED
    # Si el dial ya estaba publicado, gana lo publicado.
    own = {"repo": "acme/app"}
    assert build({"repo_profile": own})["repo_profile"] == own
    assert build(None) == {"repo_profile": dict(REPO_PROFILE_SEED)}


def test_la_siembra_trae_lo_que_el_env_cambiaba() -> None:
    effective = apply_document(Settings(_env_file=None), SEED_VALUES)
    assert effective.review_engine == "claude"
    assert effective.review_tools_roles == "correctness"
    assert effective.claude_model == "claude"


def test_lo_publicado_gana_a_la_siembra() -> None:
    document = seeded_document({"review_engine": "llm", "claude_max_turns": 2000})
    assert document["review_engine"] == "llm"
    assert document["claude_max_turns"] == 2000
    assert document["review_tools_roles"] == "correctness"
    assert set(document) == set(SEED_VALUES)


def test_sin_nada_publicado_es_la_siembra() -> None:
    assert seeded_document(None) == dict(SEED_VALUES)


def test_0003_sin_override_publicado_siembra_report() -> None:
    assert effective_max_autonomy(None) == "report"
    assert effective_max_autonomy({"max_autonomy_override": ""}) == "report"
    document = max_autonomy_document(seeded_document(None))
    assert document["max_autonomy"] == "report"
    assert "max_autonomy_override" not in document


@pytest.mark.parametrize("override", ["report", "fix_with_approval", "fix_auto", "escalate", "x"])
def test_0003_un_override_no_sube_el_techo_del_yaml(override: str) -> None:
    # El YAML de entonces decía `report`: ningún override lo subía.
    document = max_autonomy_document({"max_autonomy_override": override, "llm_max_findings": 3})
    assert document == {"max_autonomy": "report", "llm_max_findings": 3}


def test_0003_sin_la_clave_vieja_solo_anade_el_dial() -> None:
    assert max_autonomy_document({"review_engine": "llm"}) == {
        "review_engine": "llm",
        "max_autonomy": "report",
    }


def test_las_versiones_son_unicas_y_crecientes() -> None:
    versions = [migration.version for migration in MIGRATIONS]
    assert versions == sorted(set(versions))
    assert versions[0] == 1


# --- Con Postgres --------------------------------------------------------------------


def _connect() -> Any:
    import psycopg
    from psycopg.rows import dict_row

    return psycopg.connect(_URL, autocommit=True, row_factory=dict_row, prepare_threshold=0)


@pytest.fixture
def conn() -> Any:
    if not _URL:
        pytest.skip("define PANEL_CONFIG_TEST_DATABASE_URL para probar las migraciones")
    connection = _connect()
    connection.execute(
        "DROP TABLE IF EXISTS panel_sessions, panel_users, "
        "panel_config, panel_config_history, schema_migrations"
    )
    try:
        yield connection
    finally:
        connection.close()


def _upto(version: int) -> tuple[Any, ...]:
    return tuple(migration for migration in MIGRATIONS if migration.version <= version)


@_pg
def test_una_base_vacia_queda_sembrada_en_la_revision_uno(conn: Any) -> None:
    assert apply_migrations(conn, _upto(2)) == [1, 2]
    row = conn.execute("SELECT revision, overrides, actor FROM panel_config").fetchone()
    assert row["revision"] == 1
    assert row["actor"] == SEED_ACTOR
    assert row["overrides"] == json.loads(json.dumps(dict(SEED_VALUES)))
    history = conn.execute("SELECT revision, actor FROM panel_config_history").fetchall()
    assert [(item["revision"], item["actor"]) for item in history] == [(1, SEED_ACTOR)]


@_pg
def test_0003_sin_override_deja_report_en_una_revision_nueva(conn: Any) -> None:
    assert apply_migrations(conn, _upto(2)) == [1, 2]
    assert apply_migrations(conn, _upto(3)) == [3]
    row = conn.execute("SELECT revision, overrides, actor FROM panel_config").fetchone()
    assert row["revision"] == 2
    assert row["actor"] == MAX_AUTONOMY_ACTOR
    assert row["overrides"]["max_autonomy"] == "report"
    assert "max_autonomy_override" not in row["overrides"]
    assert row["overrides"]["review_engine"] == "claude"
    history = conn.execute(
        "SELECT revision, actor FROM panel_config_history ORDER BY revision"
    ).fetchall()
    assert [(item["revision"], item["actor"]) for item in history] == [
        (1, SEED_ACTOR),
        (2, MAX_AUTONOMY_ACTOR),
    ]
    effective = apply_document(Settings(_env_file=None), row["overrides"])
    assert effective.max_autonomy == "report"


@_pg
def test_0003_con_override_report_publicado_deja_report(conn: Any) -> None:
    assert apply_migrations(conn, _upto(2)) == [1, 2]
    conn.execute(
        "UPDATE panel_config SET revision = 2, overrides = overrides || %s::jsonb, "
        "actor = 'panel' WHERE id = 1",
        (json.dumps({"max_autonomy_override": "report", "llm_max_findings": 4}),),
    )
    assert apply_migrations(conn, _upto(3)) == [3]
    row = conn.execute("SELECT revision, overrides FROM panel_config").fetchone()
    assert row["revision"] == 3
    assert row["overrides"]["max_autonomy"] == "report"
    assert row["overrides"]["llm_max_findings"] == 4
    assert "max_autonomy_override" not in row["overrides"]
    # Idempotente: `schema_migrations` ya la tiene y no escribe otra revisión.
    assert apply_migrations(conn, _upto(3)) == []
    assert conn.execute("SELECT revision FROM panel_config").fetchone()["revision"] == 3


@_pg
def test_operacion_escribe_una_revision_con_los_diales_nuevos(conn: Any) -> None:
    apply_migrations(conn, _upto(3))
    conn.execute(
        "UPDATE panel_config SET revision = 5, overrides = overrides || %s::jsonb",
        (json.dumps({"llm_max_findings": 3, "decision_ttl_s": 3600.0}),),
    )
    assert apply_migrations(conn, _upto(4)) == [4]
    row = conn.execute("SELECT revision, overrides, actor FROM panel_config").fetchone()
    assert row["revision"] == 6
    assert row["actor"] == OPERATION_ACTOR
    assert row["overrides"]["llm_max_findings"] == 3
    assert row["overrides"]["decision_ttl_s"] == 3600.0
    assert row["overrides"]["llm_reviewer_enabled"] is True
    assert row["overrides"]["max_fix_lines"] == 30
    expected = operation_document(max_autonomy_document(seeded_document(None)))
    assert set(row["overrides"]) == set(expected)
    history = conn.execute(
        "SELECT revision, actor FROM panel_config_history ORDER BY revision DESC LIMIT 1"
    ).fetchone()
    assert (history["revision"], history["actor"]) == (6, OPERATION_ACTOR)
    # Idempotente: otra vuelta no escribe otra revisión.
    assert apply_migrations(conn, _upto(4)) == []
    assert conn.execute("SELECT revision FROM panel_config").fetchone()["revision"] == 6


@_pg
def test_los_documentos_se_siembran_cada_uno_en_su_revision(conn: Any) -> None:
    assert apply_migrations(conn) == _VERSIONS
    row = conn.execute("SELECT revision, overrides, actor FROM panel_config").fetchone()
    assert row["revision"] == _SEEDS
    assert row["actor"] == "migracion-0011"
    for name, (_, seed) in _DOCUMENTS.items():
        if name == "node_prompts":
            expected = persona_briefs_document(
                reviewer_roles_document({"node_prompts": json.loads(json.dumps(seed))})
            )["node_prompts"]
            assert row["overrides"][name] == expected
            continue
        assert row["overrides"][name] == json.loads(json.dumps(seed))
    actors = [
        item["actor"]
        for item in conn.execute("SELECT actor FROM panel_config_history ORDER BY revision")
    ]
    for version, _seed in _DOCUMENTS.values():
        assert f"migracion-{version:04d}" in actors


@_pg
def test_lo_ya_publicado_se_conserva_en_una_revision_nueva(conn: Any) -> None:
    first = tuple(migration for migration in MIGRATIONS if migration.version == 1)
    assert apply_migrations(conn, first) == [1]
    conn.execute(
        "INSERT INTO panel_config (id, revision, overrides, actor, updated_at) "
        "VALUES (1, 2, %s::jsonb, 'panel', now())",
        (json.dumps({"review_engine": "llm", "claude_timeout_s": 21600.0}),),
    )
    assert apply_migrations(conn) == _VERSIONS[1:]
    row = conn.execute("SELECT revision, overrides, actor FROM panel_config").fetchone()
    assert row["revision"] == 2 + _SEEDS
    assert row["overrides"]["review_engine"] == "llm"
    assert row["overrides"]["claude_timeout_s"] == 21600.0
    assert row["overrides"]["review_tools_roles"] == "correctness"


@_pg
def test_una_migracion_no_se_aplica_dos_veces(conn: Any) -> None:
    assert apply_migrations(conn) == _VERSIONS
    conn.execute(
        "UPDATE panel_config SET overrides = overrides || %s::jsonb WHERE id = 1",
        (json.dumps({"review_engine": "llm", "nota": "del operador"}),),
    )
    conn.execute(
        "INSERT INTO panel_users (username, password_hash, role, created_at) "
        "VALUES ('ana', 'hash', 'operador', now())"
    )
    antes = conn.execute("SELECT revision, overrides FROM panel_config WHERE id = 1").fetchone()
    assert apply_migrations(conn) == []
    despues = conn.execute("SELECT revision, overrides FROM panel_config WHERE id = 1").fetchone()
    assert despues["revision"] == antes["revision"] == _SEEDS
    assert despues["overrides"]["review_engine"] == "llm"
    assert despues["overrides"]["nota"] == "del operador"
    assert conn.execute("SELECT count(*) AS n FROM panel_users").fetchone()["n"] == 1


@_pg
def test_dos_procesos_a_la_vez_migran_una_sola_vez(conn: Any) -> None:
    del conn  # solo deja las tablas borradas
    results: list[list[int]] = []
    errors: list[BaseException] = []

    def migrate() -> None:
        try:
            with _connect() as own:
                results.append(apply_migrations(own))
        except BaseException as exc:  # noqa: BLE001 - el test quiere ver cualquier fallo
            errors.append(exc)

    threads = [threading.Thread(target=migrate) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert sorted(results, key=len) == [[], _VERSIONS]
    with _connect() as check:
        revision = check.execute("SELECT revision FROM panel_config").fetchone()["revision"]
        assert revision == _SEEDS


@_pg
def test_el_almacen_migra_al_arrancar(conn: Any) -> None:
    from agent_review.config_store import PostgresConfigStore

    del conn
    store = PostgresConfigStore(_URL)
    try:
        store.ensure_schema()
        publication = store.read()
    finally:
        store.close()
    assert publication.revision == _SEEDS
    assert publication.overrides["review_engine"] == "claude"
    assert publication.overrides["models_registry"]["bindings"]["verifier"] == "gemma4"
    assert publication.overrides["max_autonomy"] == "report"
    assert publication.overrides["llm_reviewer_enabled"] is True


def test_0018_sustituye_solo_el_contrato_de_fabrica_y_siembra_los_diales() -> None:
    from agent_review.migrations import (
        _INSTRUCTIONS_AFTER_0018,
        _INSTRUCTIONS_BEFORE_0018,
        instructions_without_cap,
    )
    from agent_review.node_prompts import (
        REVIEWER_INSTRUCTIONS,
        REVIEWER_INSTRUCTIONS_BEFORE_0018,
        factory_document,
    )

    assert _INSTRUCTIONS_AFTER_0018 == REVIEWER_INSTRUCTIONS
    assert _INSTRUCTIONS_BEFORE_0018 == REVIEWER_INSTRUCTIONS_BEFORE_0018
    assert "{max_findings}" not in _INSTRUCTIONS_AFTER_0018
    factory = factory_document()
    published = {
        "node_prompts": {
            "correctness": {
                "system": "s",
                "lens": "l",
                "instructions": _INSTRUCTIONS_BEFORE_0018,
            },
            "security": {
                "system": "s",
                "lens": "l",
                "instructions": "Caza solo inyección.\n" + _INSTRUCTIONS_BEFORE_0018,
            },
        },
        "review_tools_notebook_chars": 12,
    }
    migrated = instructions_without_cap(published)
    prompts = migrated["node_prompts"]
    assert isinstance(prompts, dict)
    assert prompts["correctness"]["instructions"] == REVIEWER_INSTRUCTIONS
    assert prompts["security"]["instructions"].startswith("Caza solo inyección.")
    assert migrated["review_tools_notebook_chars"] == 12
    assert migrated["review_tools_diff_page_chars"] == 8000
    assert migrated["review_tools_diff_pages_per_batch"] == 1
    assert migrated["review_tools_diff_pages_per_review"] == 4
    fresh = instructions_without_cap(lens_document({"node_prompts": NODE_PROMPTS_SEED}))
    fresh_prompts = fresh["node_prompts"]
    assert isinstance(fresh_prompts, dict)
    assert fresh_prompts["correctness"]["instructions"] == factory["correctness"]["instructions"]
    assert fresh_prompts["correctness"]["lens"] == factory["correctness"]["lens"]


def test_0015_saca_la_lente_de_las_instrucciones_y_quita_la_persona() -> None:
    from agent_review.node_prompts import REVIEWER_INSTRUCTIONS, factory_document

    base = persona_briefs_document(reviewer_roles_document({"node_prompts": NODE_PROMPTS_SEED}))
    prompts = base["node_prompts"]
    assert isinstance(prompts, dict)
    edited = dict(prompts["security"])
    edited["instructions"] = f"Caza solo inyección.\n{REVIEWER_INSTRUCTIONS}"
    loose = dict(prompts["testing"])
    loose["instructions"] = 'Devuelve {"findings": []} como máximo {max_findings}.'
    prompts = {**prompts, "security": edited, "testing": loose}
    migrated = lens_document({"node_prompts": prompts, "llm_max_findings": 7})
    seed = factory_document()
    result = migrated["node_prompts"]
    assert isinstance(result, dict)
    # Fábrica de 0009: lente nueva, sin la salida anticipada.
    assert result["correctness"]["lens"] == seed["correctness"]["lens"]
    assert result["correctness"]["instructions"] == REVIEWER_INSTRUCTIONS
    assert result["data_migration"]["lens"] == seed["data_migration"]["lens"]
    # Editada y con el contrato: el prefijo es la lente.
    assert result["security"]["lens"] == "Caza solo inyección."
    assert result["security"]["instructions"] == REVIEWER_INSTRUCTIONS
    # Sin el contrato: se conserva y la lente es la de fábrica.
    assert result["testing"]["instructions"] == loose["instructions"]
    assert result["testing"]["lens"] == seed["testing"]["lens"]
    for role in ("correctness", "security", "testing", "arch"):
        assert "persona" not in result[role]
    assert result["fixer"] == prompts["fixer"]
    assert migrated["llm_max_findings"] == 7
    assert migrated["fixer_window_lines"] == 400
    Settings(_env_file=None, node_prompts=result)
