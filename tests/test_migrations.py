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
    MIGRATIONS,
    OPERATION_ACTOR,
    OPERATION_VALUES,
    SEED_ACTOR,
    SEED_VALUES,
    apply_migrations,
    operation_document,
    seeded_document,
)
from agent_review.panel_config import apply_document, catalog
from agent_review.settings import Settings

_URL = os.environ.get("PANEL_CONFIG_TEST_DATABASE_URL", "").strip()
_pg = pytest.mark.skipif(not _URL, reason="sin PANEL_CONFIG_TEST_DATABASE_URL")


# --- Sin base de datos -------------------------------------------------------------


def test_la_siembra_cubre_el_catalogo_y_es_valida() -> None:
    names = {item.name for item in catalog()}
    assert set(SEED_VALUES) | set(OPERATION_VALUES) == names
    # Cada valor pasa la validación de su campo.
    Settings(_env_file=None, **SEED_VALUES)
    Settings(_env_file=None, **OPERATION_VALUES)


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
    names = {item.name for item in catalog() if item.section == "Operación"}
    assert set(OPERATION_VALUES) == names
    effective = apply_document(Settings(_env_file=None), operation_document(dict(SEED_VALUES)))
    assert effective.llm_reviewer_enabled is True
    assert effective.review_engine == "claude"


def test_operacion_conserva_lo_publicado() -> None:
    document = operation_document({"review_engine": "llm", "max_review_attempts": 7})
    assert document["review_engine"] == "llm"
    assert document["max_review_attempts"] == 7
    assert document["llm_reviewer_enabled"] is True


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
    hasta_dos = tuple(migration for migration in MIGRATIONS if migration.version <= 2)
    assert apply_migrations(conn, hasta_dos) == [1, 2]
    row = conn.execute("SELECT revision, overrides, actor FROM panel_config").fetchone()
    assert row["revision"] == 1
    assert row["actor"] == SEED_ACTOR
    assert row["overrides"] == json.loads(json.dumps(dict(SEED_VALUES)))
    history = conn.execute("SELECT revision, actor FROM panel_config_history").fetchall()
    assert [(item["revision"], item["actor"]) for item in history] == [(1, SEED_ACTOR)]


@_pg
def test_operacion_escribe_una_revision_con_los_diales_nuevos(conn: Any) -> None:
    hasta_dos = tuple(migration for migration in MIGRATIONS if migration.version <= 2)
    apply_migrations(conn, hasta_dos)
    conn.execute(
        "UPDATE panel_config SET revision = 5, overrides = overrides || %s::jsonb",
        (json.dumps({"llm_max_findings": 3, "decision_ttl_s": 3600.0}),),
    )
    assert apply_migrations(conn) == [4]
    row = conn.execute("SELECT revision, overrides, actor FROM panel_config").fetchone()
    assert row["revision"] == 6
    assert row["actor"] == OPERATION_ACTOR
    assert row["overrides"]["llm_max_findings"] == 3
    assert row["overrides"]["decision_ttl_s"] == 3600.0
    assert row["overrides"]["llm_reviewer_enabled"] is True
    assert row["overrides"]["max_fix_lines"] == 30
    assert set(row["overrides"]) == set(SEED_VALUES) | set(OPERATION_VALUES)
    history = conn.execute(
        "SELECT revision, actor FROM panel_config_history ORDER BY revision DESC LIMIT 1"
    ).fetchone()
    assert (history["revision"], history["actor"]) == (6, OPERATION_ACTOR)
    # Idempotente: otra vuelta no escribe otra revisión.
    assert apply_migrations(conn) == []
    assert conn.execute("SELECT revision FROM panel_config").fetchone()["revision"] == 6


@_pg
def test_lo_ya_publicado_se_conserva_en_una_revision_nueva(conn: Any) -> None:
    first = tuple(migration for migration in MIGRATIONS if migration.version == 1)
    assert apply_migrations(conn, first) == [1]
    conn.execute(
        "INSERT INTO panel_config (id, revision, overrides, actor, updated_at) "
        "VALUES (1, 2, %s::jsonb, 'panel', now())",
        (json.dumps({"review_engine": "llm", "claude_timeout_s": 21600.0}),),
    )
    assert apply_migrations(conn) == [2, 4]
    row = conn.execute("SELECT revision, overrides, actor FROM panel_config").fetchone()
    assert row["revision"] == 4
    assert row["overrides"]["review_engine"] == "llm"
    assert row["overrides"]["claude_timeout_s"] == 21600.0
    assert row["overrides"]["review_tools_roles"] == "correctness"


@_pg
def test_una_migracion_no_se_aplica_dos_veces(conn: Any) -> None:
    assert apply_migrations(conn) == [1, 2, 4]
    assert apply_migrations(conn) == []
    revision = conn.execute("SELECT revision FROM panel_config").fetchone()["revision"]
    assert revision == 2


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
    assert sorted(results, key=len) == [[], [1, 2, 4]]
    with _connect() as check:
        assert check.execute("SELECT revision FROM panel_config").fetchone()["revision"] == 2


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
    assert publication.revision == 2
    assert publication.overrides["review_engine"] == "claude"
    assert publication.overrides["llm_reviewer_enabled"] is True
