"""Hash y caducidad de las cuentas, sin HTTP."""

from __future__ import annotations

import os
import threading
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest

from agent_review.web.accounts import (
    SESSION_TTL,
    AccountRejected,
    MemoryAccounts,
    PostgresAccounts,
    hash_password,
    password_matches,
)

_URL = os.environ.get("PANEL_CONFIG_TEST_DATABASE_URL", "").strip()
_pg = pytest.mark.skipif(not _URL, reason="sin PANEL_CONFIG_TEST_DATABASE_URL")


def test_el_hash_no_guarda_la_clave_y_acepta_subir_parametros() -> None:
    stored = hash_password("contrasena-ok")
    assert "contrasena-ok" not in stored
    assert stored.startswith("scrypt$")
    assert password_matches("contrasena-ok", stored) is True
    assert password_matches("otra-clave-larga", stored) is False


def test_una_sesion_caducada_no_resuelve() -> None:
    ahora = {"t": datetime(2026, 12, 5, tzinfo=UTC)}
    store = MemoryAccounts(now=lambda: ahora["t"])
    user = store.create_first("ana", "contrasena-ok")
    session_id = store.open_session(user)
    assert store.resolve(session_id) is not None
    ahora["t"] = ahora["t"] + SESSION_TTL + timedelta(seconds=1)
    assert store.resolve(session_id) is None


def test_reponer_la_clave_invalida_la_anterior() -> None:
    store = MemoryAccounts()
    user = store.create_first("ana", "contrasena-ok")
    session_id = store.open_session(user)
    assert store.reset_password("ana", "clave-nueva-larga") is True
    assert store.resolve(session_id) is None
    assert store.authenticate("ana", "contrasena-ok") is None
    assert store.authenticate("ana", "clave-nueva-larga") is not None
    assert store.reset_password("nadie", "clave-nueva-larga") is False


@pytest.fixture
def pg_accounts() -> Iterator[PostgresAccounts]:
    import psycopg
    from psycopg.rows import dict_row

    from agent_review.migrations import apply_migrations
    from agent_review.web.accounts import PostgresAccounts

    connection = psycopg.connect(_URL, autocommit=True, row_factory=dict_row, prepare_threshold=0)
    connection.execute(
        "DROP TABLE IF EXISTS panel_sessions, panel_users, "
        "panel_config, panel_config_history, schema_migrations"
    )
    apply_migrations(connection)
    connection.close()
    store = PostgresAccounts(_URL)
    try:
        yield store
    finally:
        store.close()


@_pg
def test_postgres_reponer_la_clave_cierra_la_sesion(pg_accounts: PostgresAccounts) -> None:
    user = pg_accounts.create_first("ana", "contrasena-ok")
    session_id = pg_accounts.open_session(user)
    assert pg_accounts.resolve(session_id) is not None
    assert pg_accounts.reset_password("ana", "clave-nueva-larga") is True
    assert pg_accounts.resolve(session_id) is None
    assert pg_accounts.reset_password("nadie", "clave-nueva-larga") is False


@_pg
def test_postgres_una_sesion_caducada_no_resuelve(pg_accounts: PostgresAccounts) -> None:
    import psycopg

    user = pg_accounts.create_first("ana", "contrasena-ok")
    with psycopg.connect(_URL, autocommit=True) as connection:
        connection.execute(
            "INSERT INTO panel_sessions (id, user_id, created_at, expires_at) "
            "VALUES (%s, %s, now(), now() - interval '1 second')",
            ("caducada", user.id),
        )
    assert pg_accounts.resolve("caducada") is None


@_pg
def test_postgres_dos_altas_concurrentes_dejan_una_fila(pg_accounts: PostgresAccounts) -> None:
    codes: list[int] = []
    barrier = threading.Barrier(2)

    def alta() -> None:
        barrier.wait()
        try:
            pg_accounts.create_first("ana", "contrasena-ok")
            codes.append(201)
        except AccountRejected as exc:
            codes.append(exc.status_code)

    threads = [threading.Thread(target=alta) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(codes) == [201, 409]
