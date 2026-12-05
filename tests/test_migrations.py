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
    MIGRATIONS,
    MODELS_REGISTRY_SEED,
    REPO_PROFILE_SEED,
    SEED_ACTOR,
    SEED_VALUES,
    apply_migrations,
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
}


def test_la_siembra_cubre_el_catalogo_y_es_valida() -> None:
    names = {item.name for item in catalog()}
    # `0002` siembra los escalares; cada dial documento, su propia migración.
    assert set(SEED_VALUES) | document_dials() == names
    assert document_dials() == set(_DOCUMENTS)
    # Cada valor pasa la validación de su campo.
    Settings(_env_file=None, **SEED_VALUES)


def test_las_migraciones_de_los_documentos_son_las_5_6_y_7() -> None:
    names = {migration.version: migration.name for migration in MIGRATIONS}
    assert names[5] == "politica_de_autonomia"
    assert names[6] == "registro_de_modelos"
    assert names[7] == "perfil_del_repo"


def test_cada_documento_sembrado_pasa_su_validacion_de_publicar() -> None:
    """El contenido escrito en la migración se publicaría tal cual (040 D7)."""
    settings = Settings(_env_file=None)
    published = {name: seed for name, (_, seed) in _DOCUMENTS.items()}
    form = {**{item.name: getattr(settings, item.name) for item in catalog()}, **published}
    document = document_for(settings, form, published=published, autonomy_ceiling="report")
    for name, (_, seed) in _DOCUMENTS.items():
        assert document[name] == json.loads(json.dumps(seed))
    # El de fábrica de cada dial es lo que siembra su migración.
    for name, (_, seed) in _DOCUMENTS.items():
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
    connection.execute("DROP TABLE IF EXISTS panel_config, panel_config_history, schema_migrations")
    try:
        yield connection
    finally:
        connection.close()


@_pg
def test_una_base_vacia_queda_sembrada_en_la_revision_uno(conn: Any) -> None:
    first = tuple(migration for migration in MIGRATIONS if migration.version <= 2)
    assert apply_migrations(conn, first) == [1, 2]
    row = conn.execute("SELECT revision, overrides, actor FROM panel_config").fetchone()
    assert row["revision"] == 1
    assert row["actor"] == SEED_ACTOR
    assert row["overrides"] == json.loads(json.dumps(dict(SEED_VALUES)))
    history = conn.execute("SELECT revision, actor FROM panel_config_history").fetchall()
    assert [(item["revision"], item["actor"]) for item in history] == [(1, SEED_ACTOR)]


@_pg
def test_los_documentos_se_siembran_cada_uno_en_su_revision(conn: Any) -> None:
    assert apply_migrations(conn) == _VERSIONS
    row = conn.execute("SELECT revision, overrides, actor FROM panel_config").fetchone()
    assert row["revision"] == _SEEDS
    assert row["actor"] == "migracion-0007"
    for name, (_, seed) in _DOCUMENTS.items():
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
    assert apply_migrations(conn) == []
    revision = conn.execute("SELECT revision FROM panel_config").fetchone()["revision"]
    assert revision == _SEEDS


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
