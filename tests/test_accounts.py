"""Hash y caducidad de las cuentas, sin HTTP."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from agent_review.web.accounts import (
    SESSION_TTL,
    MemoryAccounts,
    hash_password,
    password_matches,
)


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
    store.create_first("ana", "contrasena-ok")
    assert store.reset_password("ana", "clave-nueva-larga") is True
    assert store.authenticate("ana", "contrasena-ok") is None
    assert store.authenticate("ana", "clave-nueva-larga") is not None
    assert store.reset_password("nadie", "clave-nueva-larga") is False
