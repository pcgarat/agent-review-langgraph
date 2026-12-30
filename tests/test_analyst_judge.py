"""El `juez` (090 AN13, AN14): git de verdad, casos de juguete y pasadas falsas.

El último bloque lanza al hijo real, con el harness del repo, contra un proveedor simulado.
Ningún test abre los casos apartados: `held_cases` se inyecta.
"""

from __future__ import annotations

import json
import subprocess
import threading
from collections.abc import Callable, Iterator, Mapping
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from agent_review.analyst.config import load_config
from agent_review.analyst.guard import checked_ref
from agent_review.analyst.judge import Judge, JudgeTools, eval_tools
from agent_review.analyst.judge_desk import StoreJudgeDesk
from agent_review.analyst.judge_main import build_judge, held_from
from agent_review.analyst.judge_run import (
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
from agent_review.domain.models import Finding
from agent_review.eval_heldout import CaseContent, MemoryHeldoutStore

_ROOT = Path(__file__).resolve().parents[1]
_SESSION = "an-0123abcd"
_GRANT = GatewayGrant("http://pasarela/v1", "clave-de-sesion")
_SECRETO = "caso-que-nadie-puede-nombrar"


def _git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)
    return done.stdout.decode().strip()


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
        self.recorded = 2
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
        raise AssertionError("no se usa")

    def close(self, session_id: str) -> Usage:
        return Usage(calls=self.calls_per_phase)

    # Hijo
    def run(self, **kw: Any) -> list[Finding]:
        with self._lock:
            self.runs.append(kw)
        self.on_run(kw)
        return [_hallazgo()] * self.found[kw["tree"].name]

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
            load_candidate=lambda path: {
                "name": path.stem,
                "guias": {},
                "modelos": {},
                "diales": {"texto": path.read_text(encoding="utf-8")},
            },
            recorded_calls=lambda cases: self.recorded * len(cases),
            seen_cases=lambda: self.seen,
            held_cases=self.held,
        )

        def _sweep() -> None:
            self.swept += 1

        return Judge(
            store=self.store,
            gateway=self,
            outbox=self.outbox,
            tools=tools,
            child=lambda _work: self,
            sweep=_sweep,
            sleep=lambda _s: None,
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
    judge = build_judge(config, "postgresql://nadie:clave@127.0.0.1:1/nada")
    with pytest.raises(AnalystError, match="no se pudieron leer") as caught:
        judge.tools.held_cases(tmp_path)
    assert "clave" not in str(caught.value)


def test_la_fabrica_no_se_paga_dos_veces(mundo: Mundo) -> None:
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


def test_lo_que_no_cabe_en_el_tope_no_se_empieza(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    verdict = mundo.juzga(mundo.rama(max_calls=23))
    assert verdict.verdict == INVALID
    assert "24 llamadas" in verdict.reason and mundo.opened == []


def test_una_pasada_fallida_se_repite_una_vez(mundo: Mundo) -> None:
    mundo.write("src/agent_review/nodo.py", "V = 2\n")
    fallos = iter([True])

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
    assert "candidata" in verdict.reason and "lotes sin revisar" in verdict.reason
    assert mundo.store.spent[_SESSION] == 20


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

    def do_POST(self) -> None:  # noqa: N802 - lo pide la clase
        self.rfile.read(int(self.headers["Content-Length"]))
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


def _pasada(work: Path, arbol: Path, url: str, candidate: Mapping[str, Any] | None = None) -> Any:
    case = strip_case(_ROOT / "tests/eval/gold/s-reembolso", work / "caso")
    return SubprocessChild(work, timeout_s=120).run(
        tree=arbol,
        harness=arbol,
        case=case,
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
    ejemplo = _ROOT / "tests/eval/candidatas/ejemplo.yaml"
    assert tools.load_candidate(ejemplo)["diales"]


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
