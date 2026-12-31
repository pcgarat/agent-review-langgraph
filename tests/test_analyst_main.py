"""Arranque del proceso `analista` (090)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from agent_review.analyst.config import AnalystConfig
from agent_review.analyst.main import (
    build_service,
    config_reader,
    network_fence,
    run_forever,
    start_when_ready,
)
from agent_review.claude_session import write_session
from agent_review.settings import Settings

_NETNS = "net:[4026532000]"


def _fence(path: str, **kw: Any) -> str:
    return network_fence(path, sleep=kw.pop("sleep", lambda _s: None), netns=lambda: _NETNS, **kw)


def test_la_marca_de_este_netns_abre(tmp_path: Path) -> None:
    ready = tmp_path / "ready"
    ready.write_text(_NETNS + "\n", encoding="utf-8")
    assert _fence(str(ready)) == ""


@pytest.mark.parametrize("contenido", [None, "", "net:[1]"])
def test_sin_marca_o_con_la_de_otro_arranque_no_hay_claude(
    tmp_path: Path, contenido: str | None
) -> None:
    ready = tmp_path / "ready"
    if contenido is not None:
        ready.write_text(contenido, encoding="utf-8")
    assert "analista-egress" in _fence(str(ready), wait_s=3)


def test_sin_fichero_configurado_falla_cerrado() -> None:
    assert "ANALYST_EGRESS_READY_FILE" in _fence("")


def test_espera_a_que_vuelva_el_sidecar(tmp_path: Path) -> None:
    ready = tmp_path / "ready"

    def _vuelve(_s: float) -> None:
        ready.write_text(_NETNS, encoding="utf-8")

    assert _fence(str(ready), sleep=_vuelve) == ""


def test_la_comprobacion_conoce_todos_los_secretos_del_proceso(tmp_path: Path) -> None:
    token = tmp_path / "token"
    token.write_text("sesame-de-la-pasarela\n", encoding="utf-8")
    write_session(tmp_path / "session.json", "sesion-de-claude", ttl_s=0)
    settings = Settings(
        _env_file=None,
        analyst_github_token="token-del-analista",
        database_url="postgresql://u:clave%40larga@base/x",
        redis_url="redis://redis:6379/0",
    )
    config = AnalystConfig(
        root=tmp_path, session_path=tmp_path / "session.json", gateway_token_file=token
    )
    assert set(build_service(config, settings, config_reader(settings)).secrets()) == {
        "token-del-analista",
        "postgresql://u:clave%40larga@base/x",
        "clave@larga",
        "redis://redis:6379/0",
        "sesame-de-la-pasarela",
        "sesion-de-claude",
    }


def test_arranca_cuando_contestan_redis_y_postgres() -> None:
    class Lento:
        veces = 0

        def close_abandoned(self) -> list[str]:
            self.veces += 1
            if self.veces < 3:
                raise ConnectionError
            return []

    lento = Lento()
    start_when_ready(lento, sleep=lambda _s: None)  # type: ignore[arg-type]
    assert lento.veces == 3


def test_si_el_programador_falla_lo_lanzado_a_mano_sale_igual() -> None:
    class Parar(BaseException):
        pass

    class Doble:
        vueltas = 0

        def tick(self) -> None:
            raise ConnectionError

        def poll_once(self) -> None:
            self.vueltas += 1
            if self.vueltas == 2:
                raise Parar

    doble = Doble()
    with pytest.raises(Parar):
        run_forever(doble, doble, sleep=lambda _s: None)  # type: ignore[arg-type]
    assert doble.vueltas == 2
