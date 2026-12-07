"""Qué hay que reiniciar tras publicar un dial de arranque o guardar el entorno (053, ADR-0059)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from panel_accounts import sesion_id

from agent_review.config_store import HistoryEntry, MemoryConfigStore
from agent_review.stack_status.main import create_app
from agent_review.stack_status.pending import (
    ServicePending,
    drifted,
    expected_environment,
    parse_started,
    pending_from,
)
from agent_review.stack_status.report import ContainerMissing
from agent_review.web.main import app
from agent_review.web.pending import changed_since, oldest_start, pending_restarts

_PROJECT = "agent-review"
_T0 = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)


def _container(service: str, *, state: str = "running", cid: str = "") -> dict[str, object]:
    return {
        "Id": cid or f"id-{service}",
        "State": state,
        "Status": "Up 1 minute",
        "Created": 1,
        "Labels": {
            "com.docker.compose.project": _PROJECT,
            "com.docker.compose.service": service,
        },
    }


def test_parse_started_entiende_los_nanosegundos_y_el_nunca() -> None:
    parsed = parse_started("2026-12-07T10:00:00.123456789Z")
    assert parsed == datetime(2026, 12, 7, 10, 0, 0, 123456, tzinfo=UTC)
    assert parse_started("0001-01-01T00:00:00Z") is None
    assert parse_started("") is None
    assert parse_started("ayer") is None


def test_el_entorno_esperado_es_el_del_perfil_y_funde_el_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / "stack.env"
    env_file.write_text("VCS_PROVIDER=github\nGITHUB_TOKEN=nuevo\n", encoding="utf-8")
    config = {
        "services": {
            "worker": {
                "profiles": ["stack"],
                "env_file": [{"path": str(env_file), "required": True}],
                "environment": {"GITHUB_TOKEN": "gana", "SIN_VALOR": None},
            },
            "web": {"environment": {"A": "1"}},
        }
    }
    expected = expected_environment(config)
    assert set(expected) == {"worker"}
    assert expected["worker"] == {"VCS_PROVIDER": "github", "GITHUB_TOKEN": "gana"}


def test_drifted_solo_da_nombres() -> None:
    names = drifted(
        {"VCS_PROVIDER": "github", "GITHUB_TOKEN": "nuevo", "IGUAL": "x", "VACIO": ""},
        ["VCS_PROVIDER=twg", "GITHUB_TOKEN=viejo", "IGUAL=x", "PATH=/bin"],
    )
    assert names == ["GITHUB_TOKEN", "VCS_PROVIDER"]


def test_pending_from_salta_los_parados_y_compara_solo_el_perfil() -> None:
    containers = [
        _container("worker"),
        _container("web"),
        _container("api", state="exited"),
        _container("redis", cid="desaparecido"),
    ]
    inspected = {
        "id-worker": {
            "State": {"StartedAt": "2026-12-07T10:00:00.5Z"},
            "Config": {"Env": ["VCS_PROVIDER=twg", "GITHUB_TOKEN=secreto-viejo"]},
        },
        "id-web": {"State": {"StartedAt": "2026-12-07T09:00:00Z"}, "Config": {"Env": []}},
    }

    def inspect(cid: str) -> dict[str, object]:
        if cid not in inspected:
            raise ContainerMissing(cid)
        return inspected[cid]

    found = pending_from(
        _PROJECT,
        containers,
        {"worker": {"VCS_PROVIDER": "github", "GITHUB_TOKEN": "secreto-nuevo"}},
        inspect,
    )
    by_name = {item.name: item for item in found}
    assert set(by_name) == {"web", "worker"}
    assert by_name["worker"].env == ["GITHUB_TOKEN", "VCS_PROVIDER"]
    assert by_name["web"].env == []
    assert "secreto" not in str([item.model_dump() for item in found])


def test_stack_status_sirve_lo_pendiente_y_tolera_un_fallo() -> None:
    def roto() -> list[ServicePending]:
        from agent_review.stack_launch import StackLaunchError

        raise StackLaunchError("no se pudo leer el Compose")

    ok = TestClient(
        create_app(
            pending_reader=lambda: [
                ServicePending(name="worker", started_at=_T0.isoformat(), env=["VCS_PROVIDER"])
            ]
        )
    ).get("/stack/pending")
    caido = TestClient(create_app(pending_reader=roto)).get("/stack/pending")
    assert ok.json() == {
        "available": True,
        "services": [{"name": "worker", "started_at": _T0.isoformat(), "env": ["VCS_PROVIDER"]}],
    }
    assert caido.status_code == 200
    assert caido.json() == {"available": False, "services": []}


def _entry(revision: int, overrides: dict[str, object], minutes: int) -> HistoryEntry:
    return HistoryEntry(revision, overrides, "op", _T0 + timedelta(minutes=minutes))


def test_changed_since_compara_con_lo_publicado_al_arrancar() -> None:
    history = [
        _entry(1, {"github_repo": "a", "log_level": "INFO"}, 0),
        _entry(2, {"github_repo": "a", "log_level": "DEBUG"}, 5),
        _entry(3, {"github_repo": "b", "log_level": "DEBUG"}, 10),
        _entry(4, {"github_repo": "a", "log_level": "DEBUG", "otro": 1}, 15),
    ]
    names = ["github_repo", "log_level", "twg_bin"]
    # Arrancó con la 1: log_level cambió; github_repo fue a «b» y volvió a «a».
    assert changed_since(history, names, _T0 + timedelta(minutes=1)) == ["log_level"]
    # Arrancó con la 3: github_repo volvió a «a» después.
    assert changed_since(history, names, _T0 + timedelta(minutes=11)) == ["github_repo"]
    assert changed_since(history, names, _T0 + timedelta(minutes=20)) == []
    assert changed_since([], names, _T0) == []


def test_un_cambio_deshecho_no_pide_reinicio() -> None:
    readers = {"github_repo": ["worker"]}
    history = [
        _entry(1, {"github_repo": "a"}, 0),
        _entry(2, {"github_repo": "b"}, 5),
        _entry(3, {"github_repo": "a"}, 10),
    ]
    services = [{"name": "worker", "started_at": (_T0 + timedelta(minutes=1)).isoformat()}]
    assert pending_restarts(services, readers, history) == []


def test_pending_restarts_cruza_arranque_dial_y_entorno() -> None:
    readers = {"github_repo": ["worker"], "progress_key": ["web", "worker"]}
    history = [
        _entry(1, {"github_repo": "a", "progress_key": "p"}, -120),
        _entry(2, {"github_repo": "a", "progress_key": "q"}, -10),
        _entry(3, {"github_repo": "b", "progress_key": "q"}, 10),
    ]
    services = [
        {"name": "worker", "started_at": _T0.isoformat(), "env": []},
        {"name": "web", "started_at": (_T0 - timedelta(hours=1)).isoformat(), "env": []},
        {"name": "api", "started_at": _T0.isoformat(), "env": ["VCS_PROVIDER"]},
        {"name": "redis", "started_at": _T0.isoformat(), "env": []},
    ]
    found = pending_restarts(services, readers, history)
    assert found == [
        {
            "name": "worker",
            "action": "restart",
            "restartable": True,
            "reasons": [{"kind": "dial", "name": "github_repo"}],
        },
        {
            "name": "web",
            "action": "restart",
            "restartable": False,
            "reasons": [{"kind": "dial", "name": "progress_key"}],
        },
        {
            "name": "api",
            "action": "recreate",
            "restartable": True,
            "reasons": [{"kind": "env", "name": "VCS_PROVIDER"}],
        },
    ]


def test_un_servicio_reiniciado_despues_del_cambio_no_queda_pendiente() -> None:
    readers = {"github_repo": ["worker"]}
    history = [_entry(1, {"github_repo": "a"}, -5), _entry(2, {"github_repo": "b"}, 0)]
    services = [{"name": "worker", "started_at": (_T0 + timedelta(seconds=1)).isoformat()}]
    assert pending_restarts(services, readers, history) == []


def test_oldest_start_y_el_historial_recortado() -> None:
    from agent_review.config_store import trim_history

    services = [
        {"name": "worker", "started_at": (_T0 + timedelta(minutes=7)).isoformat()},
        {"name": "web", "started_at": (_T0 + timedelta(minutes=3)).isoformat()},
        {"name": "roto", "started_at": "ayer"},
    ]
    assert oldest_start(services) == _T0 + timedelta(minutes=3)
    assert oldest_start([]) is None
    history = [_entry(1, {}, 0), _entry(2, {}, 2), _entry(3, {}, 5), _entry(4, {}, 9)]
    # La 2 regía a los 3 minutos; la 1 ya no hace falta.
    assert [e.revision for e in trim_history(history, _T0 + timedelta(minutes=3))] == [2, 3, 4]
    assert [e.revision for e in trim_history(history, _T0 - timedelta(minutes=1))] == [1, 2, 3, 4]
    assert [e.revision for e in trim_history(history, None)] == [1, 2, 3, 4]


def test_el_entorno_esperado_deshace_el_escape_de_compose() -> None:
    config = {
        "services": {
            "api": {
                "profiles": ["stack"],
                "environment": {"A": "x$$y", "B": "lit$$$$eral"},
            },
            "worker": {"profiles": ["stack"], "environment": ["C=pa$$ss"]},
        }
    }
    expected = expected_environment(config)
    assert expected == {"api": {"A": "x$y", "B": "lit$$eral"}, "worker": {"C": "pa$ss"}}
    assert drifted(expected["api"], ["A=x$y", "B=lit$$eral"]) == []


def test_api_stack_pending_lee_el_historial_y_lo_ve_el_lector() -> None:
    client = TestClient(app)
    assert client.get("/api/stack/pending").status_code == 401
    store = MemoryConfigStore()
    store.publish(expected=0, overrides={"github_repo": "reviews"}, actor="op")
    antes = datetime.now(UTC) - timedelta(hours=1)
    previous = getattr(app.state, "config_store", None)
    app.state.config_store = store
    app.state.stack_pending = lambda: {
        "available": True,
        "services": [{"name": "worker", "started_at": antes.isoformat(), "env": ["GITHUB_TOKEN"]}],
    }
    try:
        response = client.get("/api/stack/pending", headers={"X-Panel-Session": sesion_id("leo")})
    finally:
        del app.state.stack_pending
        if previous is None:
            del app.state.config_store
        else:
            app.state.config_store = previous
    assert response.status_code == 200
    assert response.json() == {
        "available": True,
        "services": [
            {
                "name": "worker",
                "action": "recreate",
                "restartable": True,
                "reasons": [
                    {"kind": "env", "name": "GITHUB_TOKEN"},
                    {"kind": "dial", "name": "github_repo"},
                ],
            }
        ],
    }


def test_api_stack_pending_sin_stack_status_no_inventa_nada() -> None:
    client = TestClient(app)
    app.state.stack_pending = lambda: {"available": False, "services": []}
    try:
        response = client.get("/api/stack/pending", headers={"X-Panel-Session": sesion_id()})
    finally:
        del app.state.stack_pending
    assert response.json() == {"available": False, "services": []}


def test_api_stack_pending_con_postgres_caido_sigue_con_el_entorno() -> None:
    from agent_review.config_store import ConfigReadError

    class Caido(MemoryConfigStore):
        def history(self, *, since=None):  # type: ignore[no-untyped-def]
            raise ConfigReadError("pool agotado")

    client = TestClient(app)
    previous = getattr(app.state, "config_store", None)
    app.state.config_store = Caido()
    app.state.stack_pending = lambda: {
        "available": True,
        "services": [{"name": "api", "started_at": _T0.isoformat(), "env": ["GITHUB_TOKEN"]}],
    }
    try:
        response = client.get("/api/stack/pending", headers={"X-Panel-Session": sesion_id()})
    finally:
        del app.state.stack_pending
        if previous is None:
            del app.state.config_store
        else:
            app.state.config_store = previous
    assert response.status_code == 200
    assert response.json()["services"] == [
        {
            "name": "api",
            "action": "recreate",
            "restartable": True,
            "reasons": [{"kind": "env", "name": "GITHUB_TOKEN"}],
        }
    ]
