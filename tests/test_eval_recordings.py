"""Grabaciones candidatas del gold set (083 D4).

Los casos con Postgres se saltan sin `PANEL_CONFIG_TEST_DATABASE_URL`, como los de
`test_migrations.py`.
"""

from __future__ import annotations

import os
from typing import Any

import pytest

from agent_review.eval_recordings import (
    CANDIDATE_CAP,
    MemoryRecordingStore,
    PostgresRecordingStore,
    RecordingStore,
    try_recordings,
)
from agent_review.migrations import MIGRATIONS, Migration

_URL = os.environ.get("PANEL_CONFIG_TEST_DATABASE_URL", "").strip()
_CONTENT = {"case": "s-uno", "case_fingerprint": "sha256:x", "calls": {"a": 0}, "order": [{}]}


def _add(store: RecordingStore, case_name: str = "s-uno") -> str:
    return store.add(
        case_name=case_name,
        recording_name="recorded.json",
        case_fingerprint="sha256:x",
        config={"name": "fabrica", "models": {"correctness": "m"}},
        model="m",
        content=_CONTENT,
    )


def _migration_27() -> Migration:
    [migration] = [item for item in MIGRATIONS if item.version == 27]
    assert migration.name == "grabaciones_candidatas"
    return migration


@pytest.fixture(params=["memoria", "postgres"])
def store(request: pytest.FixtureRequest) -> Any:
    if request.param == "memoria":
        return MemoryRecordingStore()
    if not _URL:
        pytest.skip("define PANEL_CONFIG_TEST_DATABASE_URL para probar con Postgres")
    import psycopg

    # Solo la tabla de esta migración: las demás son de `test_migrations.py`.
    with psycopg.connect(_URL, autocommit=True) as conn:
        conn.execute("DROP TABLE IF EXISTS eval_recordings")
        _migration_27().apply(conn)
    found = try_recordings(_URL)
    assert isinstance(found, PostgresRecordingStore)
    return found


def test_una_candidata_guarda_lo_que_hace_falta_para_promoverla(store: RecordingStore) -> None:
    candidate_id = _add(store)
    found = store.get(candidate_id)
    assert found is not None
    assert found.case_name == "s-uno"
    assert found.recording_name == "recorded.json"
    assert found.model == "m"
    assert found.content == _CONTENT
    assert found.promoted_at is None
    summary = found.summary()
    assert summary["calls"] == 1
    assert "content" not in summary


def test_la_corrida_y_la_promocion_se_anotan(store: RecordingStore) -> None:
    candidate_id = _add(store)
    store.attach_run(candidate_id, "ev-1")
    store.mark_promoted(candidate_id)
    found = store.get(candidate_id)
    assert found is not None
    assert found.run_id == "ev-1"
    assert found.promoted_at is not None


def test_la_lista_va_de_la_mas_nueva_a_la_mas_vieja_y_filtra_por_caso(
    store: RecordingStore,
) -> None:
    first = _add(store)
    second = _add(store)
    other = _add(store, "m-otro")
    assert [item.id for item in store.list("s-uno")] == [second, first]
    assert {item.id for item in store.list()} == {first, second, other}


def test_se_guardan_como_mucho_las_ultimas_sin_promover(store: RecordingStore) -> None:
    kept = _add(store)
    store.mark_promoted(kept)
    for _ in range(CANDIDATE_CAP + 2):
        _add(store)
    found = store.list("s-uno")
    assert len([item for item in found if item.promoted_at is None]) == CANDIDATE_CAP
    assert kept in {item.id for item in found}


def test_sin_base_no_hay_almacen() -> None:
    assert try_recordings("") is None
    assert try_recordings("postgresql://nadie@127.0.0.1:1/x") is None
