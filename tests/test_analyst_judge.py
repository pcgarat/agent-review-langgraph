"""El `juez` (090 AN13, AN14): git de verdad, casos de juguete y pasadas falsas.

El último bloque lanza al hijo real, con el harness del repo, contra un proveedor simulado.
Ningún test abre los casos apartados: `held_cases` se inyecta.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
from collections.abc import Callable, Iterator, Mapping
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from agent_review.analyst import judge as judge_module
from agent_review.analyst.autonomy import measured_values
from agent_review.analyst.config import load_config
from agent_review.analyst.gateway_client import HttpGatewayAdmin
from agent_review.analyst.guard import checked_ref
from agent_review.analyst.judge import Baseline, Judge, JudgeTools, eval_tools
from agent_review.analyst.judge_desk import StoreJudgeDesk
from agent_review.analyst.judge_main import (
    RESTARTED,
    PinnedGateway,
    build_judge,
    held_from,
    published_baseline,
    start_when_ready,
)
from agent_review.analyst.judge_run import (
    CHILD_FILE,
    GRAPH_PATHS,
    HARNESS_PATHS,
    ChildFailed,
    SubprocessChild,
    child_env,
    export_tree,
    parse_answer,
    strip_case,
)
from agent_review.analyst.judge_store import InMemoryJudgementStore, JudgeRequest
from agent_review.analyst.model import (
    AnalystError,
    AnalystSession,
    SessionCancelled,
    SessionRequest,
    Usage,
)
from agent_review.analyst.ports import GatewayGrant, JudgeDesk
from agent_review.analyst.verdict import (
    BETTER,
    INVALID,
    NOT_JUDGED,
    SMALL_SAMPLE,
    UNCLEAR,
    Verdict,
)
from agent_review.config_store import ConfigReadError, MemoryConfigStore
from agent_review.domain.models import Finding
from agent_review.eval_heldout import CaseContent, MemoryHeldoutStore
from agent_review.panel_config import factory_values
from agent_review.settings import Settings

_ROOT = Path(__file__).resolve().parents[1]
_SESSION = "an-0123abcd"
_GRANT = GatewayGrant("http://pasarela/v1", "clave-de-sesion")
_SECRETO = "caso-que-nadie-puede-nombrar"


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)
    return done.stdout.decode().strip()


@pytest.fixture(autouse=True)
def _git_aislado(monkeypatch: pytest.MonkeyPatch) -> None:
    """Los commits no dependen de la configuración de git de la máquina (el CI no tiene)."""
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", os.devnull)
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Prueba")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "prueba@example.invalid")


def _hallazgo(titulo: str = "t") -> Finding:
    return Finding.model_validate(
        {
            "id": "f1",
            "title": titulo,
            "severity": "P3",
            "file": "a.py",
            "line": 1,
            "why_it_matters": "x",
            "autofix_class": "manual",
            "owner": "human",
            "confidence": 75,
            "evidence": ["a.py:1"],
        }
    )


def _ruido(before: Any, after: Any, *, higher_better: bool) -> tuple[str, float]:
    delta = after[0] - before[0]
    if delta == 0:
        return UNCLEAR, 0.0
    return (BETTER if (delta > 0) == higher_better else "empeora"), 0.0


def _caso(root: Path, name: str) -> Path:
    case = root / name
    (case / "fixtures" / "head").mkdir(parents=True)
    (case / "labels.yaml").write_text(
        f"case: {name}\nrepo: r\npr_id: 1\nbase_sha: b\nhead_sha: h\ncaptured_at: hoy\n"
        "source: de dónde salió\npr: {title: Un PR}\n"
        "expected: [{id: L1, match: [respuesta-secreta]}]\n",
        encoding="utf-8",
    )
    (case / "diff.patch").write_text("diff\n", encoding="utf-8")
    (case / "fixtures" / "head" / "a.py").write_text("x = 1\n", encoding="utf-8")
    (case / "recorded_grafo.json").write_text("{}", encoding="utf-8")
    return case


class Mundo:
    """Un `salida.git` con su rama, y todo lo demás falso."""

    def __init__(self, tmp: Path) -> None:
        self.tmp = tmp
        self.repo = tmp / "repo"
        self.repo.mkdir()
        _git(self.repo, "init", "-q", "-b", "main")
        self.write("src/agent_review/nodo.py", "V = 1\n")
        self.write("src/agent_review/analyst/judge_child.py", "\n")
        self.write("contracts/c.json", "{}\n")
        self.write("tests/eval/harness.py", "\n")
        self.write("tests/eval/examen.py", "\n")
        self.write("tests/eval/gold/visto/labels.yaml", "expected: []\n")
        self.base = self.commit()
        self.outbox = self.repo / ".git"
        self.seen = [_caso(tmp / "vistos", f"visto-{n}") for n in range(2)]
        self.held_names = [_SECRETO]
        self.held_error = ""
        self.store = InMemoryJudgementStore()
        # Lo que «encuentra» cada lado en una pasada.
        self.found = {"base": 0, "rama": 1}
        self.on_run: Callable[[dict[str, Any]], None] = lambda _kw: None
        self.runs: list[dict[str, Any]] = []
        self.opened: list[tuple[str, int]] = []
        self.calls_per_phase = 10
        # Lo que dice la pasarela a mitad de una fase, y al cerrarla si no es lo normal.
        self.seen_calls = 0
        self.final: Usage | Exception | None = None
        self.recorded = 2
        self.desplegada = False
        self.publicado = Baseline(58, {"texto": "lo de hoy"})
        self.config_error = ""
        self.swept = 0
        self._lock = threading.Lock()

    def write(self, path: str, text: str) -> None:
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")

    def commit(self) -> str:
        _git(self.repo, "add", "-A")
        _git(self.repo, "commit", "-q", "--allow-empty", "-m", "cambio")
        return _git(self.repo, "rev-parse", "HEAD")

    def rama(self, **changes: Any) -> JudgeRequest:
        head = self.commit()
        _git(self.repo, "update-ref", checked_ref(_SESSION), head)
        request = JudgeRequest(_SESSION, self.base, head, max_calls=1000)
        return replace(request, **changes)

    # Pasarela
    def open(self, session_id: str, *, max_calls: int, ttl_s: float) -> GatewayGrant:
        self.opened.append((session_id, max_calls))
        return _GRANT

    def usage(self, session_id: str) -> Usage:
        return Usage(calls=self.seen_calls)

    def close(self, session_id: str) -> Usage:
        if isinstance(self.final, Exception):
            raise self.final
        return self.final or Usage(calls=self.calls_per_phase)

    # Hijo
    def run(self, **kw: Any) -> list[Finding]:
        with self._lock:
            self.runs.append(kw)
        self.on_run(kw)
        return [_hallazgo()] * self.found[kw["tree"].name]

    def lee(self) -> Baseline:
        if self.config_error:
            raise AnalystError(self.config_error)
        return self.publicado

    def held(self, target: Path) -> list[Path]:
        if self.held_error:
            raise AnalystError(self.held_error)
        assert list(target.iterdir()) == []
        return [_caso(target, name) for name in self.held_names]

    def judge(self) -> Judge:
        tools = JudgeTools(
            count=lambda _case, found: {
                "tp": 5 * len(found),
                "fn": 10 - 5 * len(found),
                "fp": 0,
                "fp_labeled": 0,
            },
            noise=_ruido,
            load_candidate=lambda path, _published: {
                "name": path.stem,
                "guias": {},
                "modelos": {},
                "diales": {"texto": path.read_text(encoding="utf-8")},
            },
            recorded_calls=lambda cases: self.recorded * len(cases),
            seen_cases=lambda: self.seen,
            held_cases=self.held,
            deployed=lambda base: base.name == "base" and self.desplegada,
        )

        def _sweep() -> None:
            self.swept += 1

        return Judge(
            store=self.store,
            gateway=self,
            outbox=self.outbox,
            tools=tools,
            baseline=self.lee,
            child=lambda _work: self,
            sweep=_sweep,
            sleep=lambda _s: None,
            retry_wait_s=0.0,
        )

    def juzga(self, request: JudgeRequest) -> Verdict:
        self.store.ask(request)
        assert self.judge().poll_once()
        found = self.store.get(request.session_id)
        assert found is not None and found.verdict is not None
        return found.verdict


@pytest.fixture
def mundo(tmp_path: Path) -> Mundo:
    return Mundo(tmp_path)


def test_un_cambio_de_codigo_se_mide_en_vistos_y_apartados(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    verdict = mundo.juzga(mundo.rama())
    assert verdict.verdict == BETTER and verdict.accepted
    assert verdict.seen is not None and verdict.held is not None
    assert (verdict.seen.cases, verdict.held.cases) == (2, 1)
    # Tres pasadas por lado y por caso.
    assert len(mundo.runs) == 3 * 2 * (2 + 1)
    assert verdict.usage.calls == 40 == mundo.store.spent[_SESSION]
    assert verdict.proposal == {}


def test_el_tope_es_uno_para_todas_las_fases(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    mundo.juzga(mundo.rama(max_calls=100))
    assert [left for _, left in mundo.opened] == [100, 90, 80, 70]
    assert len({name for name, _ in mundo.opened}) == 4


def test_cada_lado_corre_su_codigo_con_el_harness_de_main(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    vistos: set[tuple[str, str]] = set()

    def _mira(kw: dict[str, Any]) -> None:
        nodo = (kw["tree"] / "src/agent_review/nodo.py").read_text(encoding="utf-8")
        vistos.add((kw["harness"].name, nodo))
        assert not (kw["harness"] / "tests/eval/gold").exists()

    mundo.on_run = _mira
    mundo.juzga(mundo.rama())
    assert vistos == {("base", "V = 1\n"), ("base", "V = 2\n")}


def test_la_candidata_solo_la_recibe_su_lado_y_queda_como_propuesta(mundo: Mundo) -> None:
    mundo.write("tests/eval/candidatas/mejor.yaml", "diales: {}\n")
    verdict = mundo.juzga(mundo.rama())
    por_lado = {kw["tree"].name: kw["candidate"] for kw in mundo.runs}
    assert por_lado["base"] is None
    assert por_lado["rama"]["name"] == "mejor"
    assert verdict.proposal["diales"] == {"texto": "diales: {}\n"}


def test_con_varias_candidatas_hay_que_nombrar_una(mundo: Mundo) -> None:
    mundo.write("tests/eval/candidatas/a.yaml", "a\n")
    mundo.write("tests/eval/candidatas/b.yaml", "b\n")
    request = mundo.rama()
    verdict = mundo.juzga(request)
    assert verdict.verdict == NOT_JUDGED and "varias candidatas" in verdict.reason
    assert mundo.juzga(replace(request, candidate="b")).proposal["name"] == "b"
    assert mundo.juzga(replace(request, candidate="c")).verdict == NOT_JUDGED


def test_una_rama_que_toca_el_examen_no_se_juzga(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    verdict = mundo.juzga(mundo.rama(protected=("tests/eval/harness.py",)))
    assert verdict.verdict == NOT_JUDGED
    assert mundo.runs == [] and mundo.opened == []


def test_una_rama_que_no_cambia_el_grafo_no_gasta(mundo: Mundo) -> None:
    mundo.write("docs/nota.md", "hola\n")
    assert mundo.juzga(mundo.rama()).verdict == NOT_JUDGED
    assert mundo.opened == []


def test_una_rama_sin_comprobar_no_se_juzga(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    request = mundo.rama()
    _git(mundo.repo, "update-ref", checked_ref(_SESSION), mundo.base)
    assert mundo.juzga(request).verdict == NOT_JUDGED
    assert mundo.opened == []


def test_si_los_vistos_no_mejoran_los_apartados_no_se_abren(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    mundo.found = {"base": 1, "rama": 1}
    mundo.held_error = "no se tendría que llamar"
    verdict = mundo.juzga(mundo.rama())
    assert (verdict.verdict, verdict.held) == (UNCLEAR, None)
    assert "no mejora" in verdict.reason


def test_sin_apartados_no_es_una_mejora(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    request = mundo.rama()
    mundo.held_names = []
    verdict = mundo.juzga(request)
    assert (verdict.verdict, verdict.accepted) == (SMALL_SAMPLE, False)
    assert verdict.seen is not None and verdict.seen.verdict == BETTER
    mundo.held_error = "la base no responde"
    assert mundo.juzga(request).reason == "la base no responde"


def _almacen(files: Mapping[str, str]) -> MemoryHeldoutStore:
    """Un almacén con un caso inventado."""
    store = MemoryHeldoutStore()
    content = {path: {"encoding": "utf-8", "data": text} for path, text in files.items()}
    store.add(CaseContent(_SECRETO, "huella", content))
    return store


def test_los_apartados_salen_del_almacen_y_se_borran(
    mundo: Mundo, monkeypatch: pytest.MonkeyPatch
) -> None:
    caso = _caso(mundo.tmp / "origen", "x")
    store = _almacen(
        {name: (caso / name).read_text(encoding="utf-8") for name in ("labels.yaml", "diff.patch")}
    )
    leidos: list[Path] = []

    def _lee(target: Path) -> list[Path]:
        leidos.extend(held_from(store)(target))
        # Con sus etiquetas, así que en la carpeta donde el hijo no entra.
        assert "respuesta-secreta" in (leidos[0] / "labels.yaml").read_text(encoding="utf-8")
        assert target.parent.stat().st_mode & 0o077 == 0
        return leidos

    monkeypatch.setattr(mundo, "held", _lee)
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    verdict = mundo.juzga(mundo.rama())
    assert verdict.verdict == BETTER
    assert verdict.held is not None and verdict.held.cases == 1
    assert leidos and not leidos[0].exists()
    assert _SECRETO not in json.dumps(verdict.to_dict())


def test_un_almacen_que_falla_no_dice_que_caso_era(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    # `materialize` cita en su error la ruta que rechaza.
    store = _almacen({f"../{_SECRETO}": "x"})
    with pytest.raises(AnalystError) as caught:
        held_from(store)(tmp_path)
    assert str(caught.value) == "no se pudieron leer los casos apartados"
    assert _SECRETO not in caplog.text


def test_el_juez_de_verdad_lee_de_postgres(tmp_path: Path) -> None:
    config = replace(load_config({}), root=tmp_path)
    judge = build_judge(
        config, "postgresql://nadie:clave@127.0.0.1:1/nada", lambda: Baseline(0, {})
    )
    with pytest.raises(AnalystError, match="no se pudieron leer") as caught:
        judge.tools.held_cases(tmp_path)
    assert "clave" not in str(caught.value)


def test_la_referencia_no_se_paga_dos_veces(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    request = mundo.rama()
    mundo.juzga(request)
    mundo.runs.clear()
    assert mundo.juzga(request).verdict == BETTER
    assert {kw["tree"].name for kw in mundo.runs} == {"rama"}
    # Otra etiqueta es otro caso: las pasadas guardadas ya no valen.
    labels = mundo.seen[0] / "labels.yaml"
    labels.write_text(labels.read_text(encoding="utf-8") + "# otra\n", encoding="utf-8")
    mundo.runs.clear()
    mundo.juzga(request)
    assert sum(kw["tree"].name == "base" for kw in mundo.runs) == 3


def test_otra_forma_de_puntuar_invalida_la_referencia_guardada(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    request = mundo.rama()
    mundo.juzga(request)
    mundo.runs.clear()
    mundo.store.ask(request)
    judge = mundo.judge()
    replace(judge, tools=replace(judge.tools, scorer="otra imagen")).poll_once()
    assert {kw["tree"].name for kw in mundo.runs} == {"base", "rama"}


def test_los_dos_lados_corren_con_lo_publicado(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    verdict = mundo.juzga(mundo.rama())
    assert {kw["tree"].name for kw in mundo.runs} == {"base", "rama"}
    assert all(kw["published"] == {"texto": "lo de hoy"} for kw in mundo.runs)
    assert verdict.config_revision == 58
    assert Verdict.from_dict(verdict.to_dict()).config_revision == 58


def test_publicar_algo_que_lee_el_grafo_obliga_a_medir_otra_vez(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    request = mundo.rama()
    mundo.juzga(request)
    # Otra revisión con los mismos ajustes: vale lo pagado.
    mundo.publicado = replace(mundo.publicado, revision=59)
    mundo.runs.clear()
    assert mundo.juzga(request).config_revision == 59
    assert {kw["tree"].name for kw in mundo.runs} == {"rama"}
    mundo.publicado = Baseline(60, {"texto": "otra cosa"})
    mundo.runs.clear()
    mundo.juzga(request)
    assert {kw["tree"].name for kw in mundo.runs} == {"base", "rama"}


def test_una_propuesta_que_ya_esta_publicada_no_se_paga(mundo: Mundo) -> None:
    mundo.write("tests/eval/candidatas/una.yaml", "lo de hoy")
    verdict = mundo.juzga(mundo.rama())
    assert verdict.verdict == NOT_JUDGED and "ya tiene los ajustes" in verdict.reason
    assert mundo.opened == []


def test_sin_la_configuracion_publicada_no_se_mide(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    mundo.config_error = "no se pudo leer la configuración publicada"
    verdict = mundo.juzga(mundo.rama())
    assert verdict.verdict == NOT_JUDGED and "configuración publicada" in verdict.reason
    assert verdict.config_revision is None and mundo.opened == []


def test_la_configuracion_sale_del_almacen() -> None:
    config = MemoryConfigStore()
    config.publish(expected=0, overrides={"verifier_max_findings": 3}, actor="ana")
    found = published_baseline(Settings(_env_file=None), lambda: config)
    assert (found.revision, found.values["verifier_max_findings"]) == (1, 3)

    def _caida() -> MemoryConfigStore:
        raise ConfigReadError("host y usuario")

    with pytest.raises(AnalystError, match="configuración publicada") as caught:
        published_baseline(Settings(_env_file=None), _caida)
    assert "host" not in str(caught.value)


def test_lo_que_no_cabe_en_el_tope_no_se_empieza(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    verdict = mundo.juzga(mundo.rama(max_calls=23))
    assert verdict.verdict == INVALID
    assert "24 llamadas" in verdict.reason and mundo.opened == []


def test_una_pasada_fallida_se_repite_dos_veces(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    fallos = iter([True, True])

    def _falla(_kw: dict[str, Any]) -> None:
        if next(fallos, False):
            raise ChildFailed("modelo")

    mundo.on_run = _falla
    assert mundo.juzga(mundo.rama()).verdict == BETTER


def test_si_vuelve_a_fallar_el_grupo_no_vale_y_se_apunta_el_gasto(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")

    def _falla(kw: dict[str, Any]) -> None:
        if kw["tree"].name == "rama":
            raise ChildFailed("lotes")

    mundo.on_run = _falla
    verdict = mundo.juzga(mundo.rama())
    assert verdict.verdict == INVALID
    assert "propuesta" in verdict.reason and "lotes sin revisar" in verdict.reason
    assert mundo.store.spent[_SESSION] == 20


def test_el_gasto_se_apunta_antes_de_acabar_la_fase(mundo: Mundo) -> None:
    """Si el `juez` se reinicia a mitad, lo apuntado es lo que cuenta en el día."""
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    mundo.seen_calls = 4
    apuntado: list[int] = []
    spend = mundo.store.spend
    mundo.store.spend = lambda key, calls: (apuntado.append(calls), spend(key, calls))[1]  # type: ignore[method-assign]
    mundo.juzga(mundo.rama())
    assert apuntado[0] == 4
    # Y va acumulado: la segunda fase suma lo de la primera.
    assert 10 in apuntado and 14 in apuntado
    assert mundo.store.spent[_SESSION] == 40


def test_una_pasarela_reiniciada_no_borra_lo_gastado(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    mundo.seen_calls, mundo.final = 9, Usage()
    assert mundo.juzga(mundo.rama()).usage.calls == 36 == mundo.store.spent[_SESSION]


def test_sin_la_cuenta_se_da_por_gastado_todo_el_tope(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    mundo.final = AnalystError("la pasarela no contesta")
    verdict = mundo.juzga(mundo.rama(max_calls=100))
    assert verdict.verdict == INVALID and "agotado el tope" in verdict.reason
    assert verdict.usage.calls == 100 == mundo.store.spent[_SESSION]
    assert len(mundo.opened) == 1


class _SinCache(InMemoryJudgementStore):
    """La base se corta justo al leer o al guardar las pasadas de fábrica."""

    def reference(self, key: str, case: str) -> list[dict[str, int]]:
        raise AnalystError("la base de datos no atiende al juez")

    def keep_reference(self, key: str, case: str, passes: Any) -> None:
        raise AnalystError("la base de datos no atiende al juez")


def test_un_corte_al_usar_la_cache_no_tira_la_medida(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    mundo.store = _SinCache()
    verdict = mundo.juzga(mundo.rama())
    assert verdict.verdict == BETTER and verdict.held is not None


@pytest.mark.parametrize(
    ("fallo", "motivo"),
    [
        (AnalystError("la pasarela no contesta"), "la pasarela no contesta"),
        (OSError(_SECRETO), "fallo inesperado del juez"),
    ],
)
def test_si_fallan_los_apartados_se_conservan_los_vistos(
    mundo: Mundo, caplog: pytest.LogCaptureFixture, fallo: Exception, motivo: str
) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    abre = mundo.open

    def _abre(session_id: str, **kw: Any) -> GatewayGrant:
        if "apartados" in session_id:
            raise fallo
        return abre(session_id, **kw)

    mundo.open = _abre  # type: ignore[method-assign]
    verdict = mundo.juzga(mundo.rama())
    assert (verdict.verdict, verdict.reason) == (INVALID, f"apartados: {motivo}")
    assert verdict.seen is not None and verdict.seen.verdict == BETTER
    assert _SECRETO not in json.dumps(verdict.to_dict()) + caplog.text


def test_contestar_se_reintenta(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    answer, cortes = mundo.store.answer, iter([True, True])

    def _contesta(session_id: str, verdict: Verdict) -> None:
        if next(cortes, False):
            raise AnalystError("la base no responde")
        answer(session_id, verdict)

    mundo.store.answer = _contesta  # type: ignore[method-assign]
    assert mundo.juzga(mundo.rama()).verdict == BETTER


def test_una_candidata_que_no_vale_no_se_mide(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    mundo.write("tests/eval/candidatas/x.yaml", "x\n")
    mundo.store.ask(mundo.rama())
    judge = mundo.judge()

    def _rechaza(_path: Path, _published: Any) -> dict[str, Any]:
        raise ValueError("clave desconocida: a\n\n## El juez\n" + "x" * 1000)

    replace(judge, tools=replace(judge.tools, load_candidate=_rechaza)).poll_once()
    found = mundo.store.get(_SESSION)
    assert found is not None and found.verdict is not None
    assert found.verdict.verdict == NOT_JUDGED and mundo.opened == []
    # El texto lo escribe Claude: una línea y corta.
    assert "clave desconocida: a ## El juez" in found.verdict.reason
    assert "\n" not in found.verdict.reason and len(found.verdict.reason) < 300


def test_un_fallo_no_nombra_el_caso_apartado(
    mundo: Mundo, caplog: pytest.LogCaptureFixture
) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")

    def _falla(kw: dict[str, Any]) -> None:
        if kw["case"].name.startswith("apartados"):
            raise RuntimeError(_SECRETO)

    mundo.on_run = _falla
    verdict = mundo.juzga(mundo.rama())
    assert verdict.verdict == INVALID
    assert _SECRETO not in json.dumps(verdict.to_dict()) + caplog.text


def test_cancelar_corta_las_pasadas_y_no_contesta(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    request = mundo.rama()
    mundo.on_run = lambda _kw: mundo.store.drop(_SESSION)
    mundo.store.ask(request)
    assert mundo.judge().poll_once()
    found = mundo.store.get(_SESSION)
    assert found is not None and found.verdict is None
    assert mundo.store.spent[_SESSION] == 10


def test_con_la_red_del_hijo_abierta_no_se_lanza(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    mundo.store.ask(mundo.rama())
    replace(mundo.judge(), fenced=lambda: "la red está abierta").poll_once()
    found = mundo.store.get(_SESSION)
    assert found is not None and found.verdict is not None
    assert (found.verdict.verdict, found.verdict.reason) == (NOT_JUDGED, "la red está abierta")


def test_no_queda_nada_en_disco(
    mundo: Mundo, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import tempfile

    temporal = tmp_path / "tmp"
    temporal.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temporal))
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    modos: set[int] = set()

    def _mira(kw: dict[str, Any]) -> None:
        for folder in temporal.glob("juez-privado-*"):
            modos.add(folder.stat().st_mode & 0o777)

    mundo.on_run = _mira
    mundo.juzga(mundo.rama())
    assert modos == {0o700}
    assert list(temporal.iterdir()) == []
    assert mundo.swept >= 4


# --- Lo que ve el hijo ---------------------------------------------------------------


def test_el_caso_llega_al_hijo_sin_respuestas(tmp_path: Path) -> None:
    copia = strip_case(_caso(tmp_path, "uno"), tmp_path / "copia")
    texto = "".join(p.read_text(encoding="utf-8") for p in copia.rglob("*") if p.is_file())
    assert "respuesta-secreta" not in texto and "de dónde salió" not in texto
    assert "Un PR" in texto
    assert sorted(p.name for p in copia.iterdir()) == ["diff.patch", "fixtures", "labels.yaml"]


def test_el_entorno_del_hijo_es_una_lista_cerrada(tmp_path: Path) -> None:
    env = child_env(tree=tmp_path, harness=tmp_path, scratch=tmp_path, grant=_GRANT)
    assert set(env) == {
        "PATH",
        "HOME",
        "TMPDIR",
        "LANG",
        "PYTHONPATH",
        "PYTHONDONTWRITEBYTECODE",
        "PYTHONNOUSERSITE",
        "LLM_GATEWAY_URL",
        "LLM_API_KEY",
    }
    assert env["LLM_API_KEY"] == _GRANT.key


def test_un_arbol_con_enlaces_no_se_extrae(mundo: Mundo) -> None:
    (mundo.repo / "src/agent_review/enlace.py").symlink_to("/etc/passwd")
    head = mundo.commit()
    with pytest.raises(AnalystError, match="enlace"):
        export_tree(mundo.outbox, head, GRAPH_PATHS, mundo.tmp / "arbol")


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        (b"", "grafo"),
        (b"Traceback", "salida"),
        (b"[]", "salida"),
        (b'{"ok": false, "code": "modelo"}', "modelo"),
        (b'{"ok": false, "code": "texto libre del hijo"}', "grafo"),
        (b'{"ok": true, "published": [{"id": 1}]}', "salida"),
        (b'{"ok": true, "published": "x"}', "salida"),
    ],
)
def test_de_la_salida_del_hijo_solo_se_aceptan_hallazgos(raw: bytes, code: str) -> None:
    with pytest.raises(ChildFailed) as caught:
        parse_answer(raw)
    assert caught.value.code == code


# --- El hijo de verdad ---------------------------------------------------------------


class _Proveedor(BaseHTTPRequestHandler):
    keys: set[str] = set()
    bodies: list[str] = []

    def do_POST(self) -> None:  # noqa: N802 - lo pide la clase
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        type(self).bodies.append(raw.decode("utf-8"))
        type(self).keys.add(self.headers.get("Authorization", ""))
        message = {"role": "assistant", "content": '{"findings": []}'}
        body = json.dumps(
            {
                "id": "x",
                "object": "chat.completion",
                "model": "m",
                "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            }
        ).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: Any) -> None:
        pass


@pytest.fixture
def proveedor() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Proveedor)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}/v1"
    server.shutdown()


@pytest.fixture
def arbol(tmp_path: Path) -> Path:
    """El árbol de trabajo tal como está, con la forma que deja `export_tree`."""
    import shutil

    root = tmp_path / "arbol"
    for path in HARNESS_PATHS:
        ignore = shutil.ignore_patterns("gold", "__pycache__")
        shutil.copytree(_ROOT / path, root / path, ignore=ignore)
    return root


def _pasada(
    work: Path,
    arbol: Path,
    url: str,
    candidate: Mapping[str, Any] | None = None,
    **publicado: Any,
) -> Any:
    case = strip_case(_ROOT / "tests/eval/gold/s-reembolso", work / "caso")
    return SubprocessChild(work, timeout_s=120).run(
        tree=arbol,
        harness=arbol,
        case=case,
        published=measured_values(Settings(_env_file=None), {**factory_values(), **publicado}),
        candidate=candidate,
        grant=GatewayGrant(url, "clave-del-hijo"),
        stop=lambda: False,
    )


def test_el_hijo_corre_el_grafo_de_verdad(tmp_path: Path, arbol: Path, proveedor: str) -> None:
    _Proveedor.keys.clear()
    found = _pasada(tmp_path, arbol, proveedor)
    assert isinstance(found, list)
    assert _Proveedor.keys == {"Bearer clave-del-hijo"}
    # Lo suyo se borra al acabar.
    assert list(tmp_path.glob("pasada-*")) == []


def test_el_hijo_aplica_la_candidata(tmp_path: Path, arbol: Path, proveedor: str) -> None:
    """Sin esto se compararía la fábrica con la fábrica y saldría un veredicto igual."""
    guias = {"correctness": {"guide": "MARCA-DE-LA-CANDIDATA"}}
    candidata = {"name": "x", "guias": guias, "modelos": {}, "diales": {}}
    _Proveedor.bodies.clear()
    _pasada(tmp_path, arbol, proveedor, candidata)
    assert any("MARCA-DE-LA-CANDIDATA" in body for body in _Proveedor.bodies)


def test_el_hijo_corre_con_lo_publicado_y_la_candidata_va_encima(
    tmp_path: Path, arbol: Path, proveedor: str
) -> None:
    prompts: Any = factory_values()["node_prompts"]
    prompts = {role: dict(body) for role, body in prompts.items()}
    prompts["correctness"]["guide"] = "GUIA-PUBLICADA"
    _Proveedor.bodies.clear()
    (tmp_path / "a").mkdir()
    _pasada(tmp_path / "a", arbol, proveedor, node_prompts=prompts)
    assert any("GUIA-PUBLICADA" in body for body in _Proveedor.bodies)
    guias = {"correctness": {"guide": "GUIA-PROPUESTA"}}
    candidata = {"name": "x", "guias": guias, "modelos": {}, "diales": {}}
    _Proveedor.bodies.clear()
    (tmp_path / "b").mkdir()
    _pasada(tmp_path / "b", arbol, proveedor, candidata, node_prompts=prompts)
    assert any("GUIA-PROPUESTA" in body for body in _Proveedor.bodies)
    assert not any("GUIA-PUBLICADA" in body for body in _Proveedor.bodies)


@pytest.mark.parametrize(
    ("scope", "ahora", "propuesta"),
    [({"batch_max_chars": 1700}, 1700, 1700), ({}, 20_000, 30_000)],
)
def test_lo_que_fija_el_caso_manda_tambien_sobre_la_propuesta(
    monkeypatch: pytest.MonkeyPatch, scope: dict[str, Any], ahora: int, propuesta: int
) -> None:
    """Si no, 30 000 se mediría contra los 1700 del caso y no contra lo publicado."""
    import sys
    from types import SimpleNamespace

    from agent_review.analyst import judge_child

    lotes: list[int] = []

    def _corre(_case: Any, *, settings: Settings, models: Any) -> Any:
        del models
        lotes.append(settings.llm_batch_max_chars)
        return SimpleNamespace(failed=[], verifications={}, published=[])

    def _encima(settings: Settings, candidata: Any) -> Settings:
        return settings.model_copy(update=candidata.diales)

    harness = SimpleNamespace(
        load_case=lambda _dir: SimpleNamespace(name="x", scope=scope),
        CaseModels=lambda _roles, _live: None,
        run_graph_case=_corre,
        verifier_failed=lambda _item: False,
    )
    candidata = SimpleNamespace(Candidata=SimpleNamespace, apply_candidata=_encima)
    monkeypatch.setitem(sys.modules, "harness", harness)
    monkeypatch.setitem(sys.modules, "examen", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "candidata", candidata)
    publicado = measured_values(Settings(_env_file=None), {"llm_batch_max_chars": 20_000})
    judge_child.review(Path("/nada"), publicado, None)
    judge_child.review(Path("/nada"), publicado, {"diales": {"llm_batch_max_chars": 30_000}})
    assert lotes == [ahora, propuesta]


def _review(monkeypatch: pytest.MonkeyPatch, **fallo: Any) -> dict[str, Any]:
    """`review` del hijo con un harness falso en el que falla una sola cosa."""
    import sys
    from types import SimpleNamespace

    from agent_review import eval_jobs, models_registry
    from agent_review.analyst import judge_child

    def _corre(_case: Any, *, settings: Any, models: Any) -> Any:
        models.live("correctness").failure = fallo.get("puerto", "")
        models.live("verifier").failure = "lo repite él"
        return SimpleNamespace(
            failed=fallo.get("lotes", []), verifications=fallo.get("verificador", {}), published=[]
        )

    registro = SimpleNamespace(roles={}, port_for=lambda _role: None)
    harness = SimpleNamespace(
        load_case=lambda _dir: None,
        CaseModels=lambda _roles, live: SimpleNamespace(live=live),
        run_graph_case=_corre,
        verifier_failed=lambda item: item == "mal",
    )
    examen = SimpleNamespace(LivePort=lambda _port: SimpleNamespace(failure=""))
    monkeypatch.setitem(sys.modules, "harness", harness)
    monkeypatch.setitem(sys.modules, "examen", examen)
    monkeypatch.setitem(sys.modules, "candidata", SimpleNamespace())
    monkeypatch.setattr(eval_jobs, "graph_settings", lambda _case, _base: None)
    monkeypatch.setattr(models_registry.ModelRegistry, "from_settings", lambda *_a, **_kw: registro)
    return judge_child.review(Path("/nada"), {}, None)


@pytest.mark.parametrize(
    ("fallo", "code"),
    [
        ({"lotes": ["lote-1"]}, "lotes"),
        ({"verificador": {"f1": "mal"}}, "modelo"),
        ({"puerto": "503"}, "modelo"),
    ],
)
def test_un_fallo_del_proveedor_no_es_cero_hallazgos(
    monkeypatch: pytest.MonkeyPatch, fallo: dict[str, Any], code: str
) -> None:
    assert _review(monkeypatch, **fallo) == {"ok": False, "code": code}


def test_sin_fallos_el_hijo_devuelve_sus_hallazgos(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _review(monkeypatch) == {"ok": True, "published": []}


@pytest.mark.parametrize("motivo", ["tiempo", "cancelada"])
def test_un_hijo_colgado_se_corta_y_no_queda_vivo(tmp_path: Path, motivo: str) -> None:
    arbol = tmp_path / "arbol"
    hijo = arbol / CHILD_FILE
    hijo.parent.mkdir(parents=True)
    pid_file = tmp_path / "pid"
    hijo.write_text(
        f"import os, time\nopen({str(pid_file)!r}, 'w').write(str(os.getpid()))\ntime.sleep(60)\n",
        encoding="utf-8",
    )

    def _escrito() -> bool:
        return pid_file.is_file() and pid_file.read_text(encoding="utf-8") != ""

    child = SubprocessChild(tmp_path, timeout_s=3.0 if motivo == "tiempo" else 60.0, poll_s=0.05)
    with pytest.raises((ChildFailed, SessionCancelled)) as caught:
        child.run(
            tree=arbol,
            harness=arbol,
            case=tmp_path,
            published={},
            candidate=None,
            grant=_GRANT,
            stop=lambda: motivo == "cancelada" and _escrito(),
        )
    if motivo == "tiempo":
        assert isinstance(caught.value, ChildFailed) and caught.value.code == "tiempo"
    else:
        assert isinstance(caught.value, SessionCancelled)
    with pytest.raises(ProcessLookupError):
        os.kill(int(pid_file.read_text(encoding="utf-8")), 0)


def test_el_hijo_recibe_la_pasarela_por_su_direccion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No tiene DNS: con el nombre, ninguna pasada llegaría a la pasarela."""
    grant = GatewayGrant("http://analista-gateway:4100/v1", "clave")
    monkeypatch.setattr(HttpGatewayAdmin, "open", lambda *_a, **_kw: grant)
    gateway = PinnedGateway("http://analista-gateway:4100", tmp_path / "token")
    monkeypatch.setattr(gateway, "resolve", {"analista-gateway": "172.20.0.9"}.__getitem__)
    pinned = gateway.open("an-1", max_calls=1, ttl_s=1.0)
    assert pinned == GatewayGrant("http://172.20.0.9:4100/v1", "clave")

    def _sin_dns(_name: str) -> str:
        raise OSError("sin dns")

    monkeypatch.setattr(gateway, "resolve", _sin_dns)
    with pytest.raises(AnalystError, match="no se encuentra la pasarela"):
        gateway.open("an-1", max_calls=1, ttl_s=1.0)


def test_el_hijo_importa_el_codigo_del_arbol_que_se_mide(
    tmp_path: Path, arbol: Path, proveedor: str
) -> None:
    (arbol / "src/agent_review/graph/build.py").write_text("raise SystemError\n")
    with pytest.raises(ChildFailed) as caught:
        _pasada(tmp_path, arbol, proveedor)
    assert caught.value.code == "grafo"


def test_un_proveedor_que_no_responde_no_es_una_review_sin_hallazgos(
    tmp_path: Path, arbol: Path
) -> None:
    with pytest.raises(ChildFailed):
        _pasada(tmp_path, arbol, "http://127.0.0.1:1/v1")


def test_las_herramientas_de_verdad_puntuan_un_caso_visto() -> None:
    tools = eval_tools(lambda _target: [])
    cases = tools.seen_cases()
    assert len(cases) >= 7
    counts = tools.count(cases[0], [])
    assert counts["tp"] == 0 and counts["fn"] > 0
    assert tools.recorded_calls(cases) > 100
    assert len(tools.scorer) == 64
    ejemplo = _ROOT / "tests/eval/candidatas/ejemplo.yaml"
    publicado = measured_values(Settings(_env_file=None), {})
    assert tools.load_candidate(ejemplo, publicado)["diales"]


def test_una_candidata_que_choca_con_lo_publicado_no_se_paga(tmp_path: Path) -> None:
    """El reparto vale sobre la fábrica, pero lo publicado ya usa ese modelo al verificar."""
    tools = eval_tools(lambda _target: [])
    fabrica = measured_values(Settings(_env_file=None), {})
    path = tmp_path / "una.yaml"
    libre = next(
        name
        for name, body in fabrica["models_registry"]["models"].items()
        if body["kind"] == "chat" and name != fabrica["llm_model_verifier"]
    )
    path.write_text(f"modelos: {{correctness: {libre}}}\n", encoding="utf-8")
    assert tools.load_candidate(path, fabrica)["modelos"] == {"correctness": libre}
    with pytest.raises(ValueError):
        tools.load_candidate(path, {**fabrica, "llm_model_verifier": libre})


# --- Quien espera --------------------------------------------------------------------


def _sesion(**changes: Any) -> AnalystSession:
    request = SessionRequest(max_calls=1, timeout_s=1.0, judge_max_calls=100)
    session = AnalystSession(_SESSION, request, base_sha="b" * 40, head_sha="c" * 40)
    return replace(session, **changes)


class _Espera:
    def __init__(self, store: InMemoryJudgementStore, on_sleep: Callable[[], None]) -> None:
        self.progress: list[str] = []
        self.desk = StoreJudgeDesk(store, sleep=lambda _s: on_sleep())

    def __call__(self, session: AnalystSession, cancelled: Callable[[], bool] = lambda: False):
        return self.desk.judge(
            session, candidate="", on_progress=self.progress.append, cancelled=cancelled
        )


def test_espera_y_ensena_por_donde_va() -> None:
    store = InMemoryJudgementStore()

    def _avanza() -> None:
        if store.claim() is not None:
            store.beat(_SESSION, "va por la mitad")
        else:
            store.answer(_SESSION, Verdict(BETTER))

    espera = _Espera(store, _avanza)
    assert isinstance(espera.desk, JudgeDesk)
    assert espera(_sesion()).accepted
    assert espera.progress == ["va por la mitad"]


def test_un_juez_parado_no_pierde_el_trabajo_de_claude() -> None:
    store = InMemoryJudgementStore()

    def _pasa_el_rato() -> None:
        store.now += 120.0

    verdict = _Espera(store, _pasa_el_rato)(_sesion())
    assert verdict.verdict == NOT_JUDGED and "servicio juez" in verdict.reason
    # Si el juez arranca después, no mide para nadie.
    assert store.claim() is None


def test_un_analista_reiniciado_retira_lo_que_encargo() -> None:
    """El `juez` corta en su siguiente señal y queda libre para la sesión siguiente."""
    store = InMemoryJudgementStore()
    store.ask(JudgeRequest(_SESSION, "b" * 40, "c" * 40, 100))
    assert store.claim() is not None and store.beat(_SESSION, "mide")
    StoreJudgeDesk(store).abandon()
    assert not store.beat(_SESSION, "mide")
    store.ask(JudgeRequest("an-siguiente", "b" * 40, "c" * 40, 100))
    siguiente = store.claim()
    assert siguiente is not None and siguiente.session_id == "an-siguiente"


def test_un_corte_de_la_base_no_acaba_la_espera(monkeypatch: pytest.MonkeyPatch) -> None:
    store = InMemoryJudgementStore()
    leer, cortes = store.get, iter([True, True])

    def _get(session_id: str) -> Any:
        if next(cortes, False):
            raise AnalystError("la base no responde")
        return leer(session_id)

    def _contesta() -> None:
        store.claim()
        store.answer(_SESSION, Verdict(BETTER))

    monkeypatch.setattr(store, "get", _get)
    assert _Espera(store, _contesta)(_sesion()).accepted
    # Si dura más de la cuenta, se cansa.
    cortes = iter([True] * 1000)
    verdict = _Espera(store, lambda: None)(_sesion())
    assert (verdict.verdict, verdict.reason) == (NOT_JUDGED, "la base no responde")


def test_al_arrancar_el_juez_contesta_lo_que_quedo_a_medias(mundo: Mundo) -> None:
    mundo.store.ask(JudgeRequest(_SESSION, "b" * 40, "c" * 40, 100))
    mundo.store.claim()
    cerrar, cortes = mundo.store.close_started, iter([True])

    def _cierra(verdict: Verdict) -> list[str]:
        if next(cortes, False):
            raise AnalystError("aún no hay base")
        return cerrar(verdict)

    mundo.store.close_started = _cierra  # type: ignore[method-assign]
    start_when_ready(mundo.judge(), sleep=lambda _s: None)
    found = mundo.store.get(_SESSION)
    assert found is not None and found.verdict is not None
    assert (found.verdict.verdict, found.verdict.reason) == (NOT_JUDGED, RESTARTED)


def test_cancelar_retira_el_encargo() -> None:
    store = InMemoryJudgementStore()
    with pytest.raises(SessionCancelled):
        _Espera(store, lambda: None)(_sesion(), lambda: True)
    assert store.claim() is None


@pytest.mark.parametrize(
    "session",
    [
        _sesion(protected=["tests/eval/harness.py"]),
        _sesion(request=SessionRequest(max_calls=1, timeout_s=1.0)),
    ],
)
def test_lo_que_no_se_puede_juzgar_ni_se_encarga(session: AnalystSession) -> None:
    store = InMemoryJudgementStore()
    assert _Espera(store, lambda: None)(session).verdict == NOT_JUDGED
    assert store.get(_SESSION) is None


@pytest.mark.parametrize("desplegada", [True, False])
def test_el_veredicto_dice_si_la_base_es_la_desplegada(mundo: Mundo, desplegada: bool) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    mundo.desplegada = desplegada
    verdict = mundo.juzga(mundo.rama())
    assert verdict.deployed is desplegada
    assert Verdict.from_dict(verdict.to_dict()).deployed is desplegada


def test_la_base_es_la_desplegada_solo_con_el_mismo_codigo(tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[1]
    references = "image/claude/skills/ce-code-review/references"
    for path in ("src/agent_review", references):
        shutil.copytree(root / path, tmp_path / path, ignore=shutil.ignore_patterns("__pycache__"))
    assert judge_module._is_deployed(tmp_path)
    nodo = tmp_path / "src/agent_review/scope.py"
    nodo.write_text(nodo.read_text(encoding="utf-8") + "\n# otro\n", encoding="utf-8")
    assert not judge_module._is_deployed(tmp_path)
