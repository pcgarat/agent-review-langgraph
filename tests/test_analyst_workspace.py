"""El clon del analista y las mediciones que recibe (090 AN6). Git real, sin red.

La suite corre sin privilegios: aquí Claude y el servicio son el mismo usuario. Los casos
de `_root` prueban la separación de verdad y piden root y un usuario `claude`, como en la
imagen `analista`; fuera de ella se saltan.
"""

from __future__ import annotations

import dataclasses
import json
import os
import pwd
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from agent_review.analyst import exports
from agent_review.analyst import workspace as module
from agent_review.analyst.layout import CLAUDE_USER, Layout, run_as_claude
from agent_review.analyst.model import (
    DONE,
    FAILED,
    NO_GAIN,
    AnalystError,
    AnalystSession,
    SessionRequest,
)
from agent_review.analyst.ports import Prepared, Workspace
from agent_review.analyst.store import InMemoryAnalystStore
from agent_review.analyst.workspace import AUTHOR_EMAIL, BUNDLE_FILE, GitWorkspace
from agent_review.eval_runs import MemoryEvalRunStore

_IS_ROOT = os.geteuid() == 0


def _claude_exists() -> bool:
    try:
        pwd.getpwnam(CLAUDE_USER)
    except KeyError:
        return False
    return True


_root = pytest.mark.skipif(
    not (_IS_ROOT and _claude_exists()), reason="pide root y el usuario claude"
)
pytestmark = pytest.mark.skipif(
    _IS_ROOT and not _claude_exists(), reason="root sin el usuario claude"
)

_ENV = {
    "PATH": os.environ.get("PATH", ""),
    "HOME": "/nonexistent",
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_CONFIG_GLOBAL": os.devnull,
}


def _git(cwd: Path, *args: str) -> str:
    identity = ("-c", "user.name=Prueba", "-c", "user.email=prueba@example.invalid")
    done = subprocess.run(
        ["git", *identity, *args], cwd=cwd, env=_ENV, capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr
    return done.stdout.strip()


def _commit(repo: Path, name: str, text: str) -> str:
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-qm", f"cambia {name}")
    return _git(repo, "rev-parse", "HEAD")


@pytest.fixture
def base() -> Iterator[Path]:
    # No `tmp_path`: con root es 0700 y el usuario `claude` no podría entrar.
    folder = Path(tempfile.mkdtemp(prefix="analista-"))
    folder.chmod(0o755)
    yield folder
    shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
def origin(base: Path) -> Path:
    repo = base / "origen"
    repo.mkdir()
    _git(repo, "init", "-q", "--initial-branch=main")
    _commit(repo, "tests/eval/gold/s-uno/labels.yaml", "case: s-uno\n")
    _commit(repo, "tests/eval/gold/s-dos/labels.yaml", "case: s-dos\n")
    _commit(repo, "README.md", "hola\n")
    return repo


@dataclasses.dataclass
class Bench:
    """Un espacio de trabajo con sus almacenes en memoria."""

    root: Path
    origin: Path
    runs: MemoryEvalRunStore
    sessions: InMemoryAnalystStore
    workspace: GitWorkspace

    def session(self, **request: Any) -> AnalystSession:
        return self.sessions.create(
            SessionRequest(**{"max_calls": 300, "timeout_s": 3600.0, **request}), actor="ana"
        )

    def close(self, session: AnalystSession, state: str = NO_GAIN, **fields: Any) -> None:
        for name, value in fields.items():
            setattr(session, name, value)
        session.state = state
        self.sessions.save(session)

    def claude(self, prepared: Prepared, script: str) -> None:
        """Lo que haría Claude dentro de su clon."""
        done = run_as_claude(
            ["sh", "-ec", script], layout=Layout(self.root), cwd=prepared.clone, timeout_s=60
        )
        assert done.returncode == 0, done.stderr


@pytest.fixture
def bench(base: Path, origin: Path) -> Bench:
    runs, sessions = MemoryEvalRunStore(), InMemoryAnalystStore()
    root = base / "analista"
    workspace = GitWorkspace(
        Layout(root), repo="x/y", runs=runs, sessions=sessions, url=str(origin)
    )
    assert isinstance(workspace, Workspace)
    return Bench(root, origin, runs, sessions, workspace)


def _clone_git(prepared: Prepared, *args: str) -> str:
    """Git sobre el clon desde el test, sin fiarse de su dueño."""
    return _git(prepared.clone, "-c", f"safe.directory={prepared.clone}", *args)


def _read(prepared: Prepared, name: str) -> dict[str, Any]:
    body = json.loads((prepared.inputs / name).read_text(encoding="utf-8"))
    assert isinstance(body, dict)
    return body


# --- El clon ----------------------------------------------------------------------------


def test_el_clon_sale_de_main_en_la_rama_de_la_sesion(bench: Bench) -> None:
    session = bench.session()
    prepared = bench.workspace.prepare(session)
    head = _git(bench.origin, "rev-parse", "main")
    assert prepared.base_sha == head
    assert prepared.branch == f"analista/{session.id}"
    assert _clone_git(prepared, "rev-parse", "HEAD") == head
    assert _clone_git(prepared, "symbolic-ref", "--short", "HEAD") == prepared.branch
    assert _clone_git(prepared, "rev-parse", "main") == head
    assert _clone_git(prepared, "status", "--porcelain") == ""
    assert (prepared.clone / "README.md").read_text(encoding="utf-8") == "hola\n"
    # La historia entera: Claude la consulta para entender un cambio.
    assert _clone_git(prepared, "rev-list", "--count", "HEAD") == "3"
    assert list(prepared.delivery.iterdir()) == []


def test_el_clon_no_tiene_a_donde_empujar_y_firma_como_el_analista(bench: Bench) -> None:
    prepared = bench.workspace.prepare(bench.session())
    assert _clone_git(prepared, "remote") == ""
    bench.claude(prepared, "echo x > nuevo && git add nuevo && git commit -qm nuevo")
    author = _clone_git(prepared, "log", "-1", "--format=%an <%ae> %cn <%ce>")
    assert author == f"Analista <{AUTHOR_EMAIL}> Analista <{AUTHOR_EMAIL}>"
    config = (prepared.clone / ".git" / "config").read_text(encoding="utf-8")
    assert str(bench.root) not in config
    with pytest.raises(AssertionError):
        bench.claude(prepared, "git push")


def test_nada_de_la_sesion_anterior_pasa_a_la_siguiente(bench: Bench) -> None:
    first = bench.session()
    before = bench.workspace.prepare(first)
    bench.claude(
        before,
        """
        echo sucio > README.md; echo x > suelto; mkdir -p .venv/lib; echo x > .venv/lib/y
        mkdir -p .git/hooks; echo 'exit 1' > .git/hooks/pre-commit; chmod +x .git/hooks/pre-commit
        git config alias.st status; git config core.hooksPath /tmp/otros
        git branch otra
        printf '[core]\\n\\thooksPath = /tmp/otros\\n' > "$HOME/.gitconfig"
        mkdir -p "$HOME/.config/git" "$HOME/.cache/uv"
        echo '* text' > "$HOME/.config/git/attributes"
        echo resto > "$HOME/tmp/resto"
        echo rueda > "$HOME/.cache/uv/rueda"
        echo informe > "$1"
        """.replace('"$1"', f"'{before.delivery}/informe.md'"),
    )
    bench.close(first)
    newer = _commit(bench.origin, "README.md", "hola otra vez\n")

    prepared = bench.workspace.prepare(bench.session())
    assert prepared.base_sha == newer
    assert (prepared.clone / "README.md").read_text(encoding="utf-8") == "hola otra vez\n"
    assert {path.name for path in prepared.clone.iterdir()} == {".git", "README.md", "tests"}
    assert not (prepared.clone / ".git" / "hooks").exists()
    config = _clone_git(prepared, "config", "--local", "--list")
    assert "alias" not in config and "hookspath" not in config
    branches = _clone_git(prepared, "for-each-ref", "--format=%(refname:short)").splitlines()
    assert sorted(branches) == sorted([prepared.branch, "main"])
    assert not before.delivery.exists()
    assert not before.inputs.exists()
    # El HOME sigue, con sus cachés; su git y sus temporales, no.
    home = bench.root / "claude"
    bench.claude(prepared, 'test -f "$HOME/.cache/uv/rueda"')
    bench.claude(prepared, '! test -e "$HOME/.gitconfig" && ! test -e "$HOME/.config/git"')
    bench.claude(prepared, 'test -z "$(ls -A "$HOME/tmp")"')
    assert home.is_dir()


def test_repetir_la_preparacion_de_una_sesion_no_falla(bench: Bench) -> None:
    session = bench.session()
    assert bench.workspace.prepare(session) == bench.workspace.prepare(session)


def test_borrar_el_clon_no_sigue_enlaces(bench: Bench, base: Path) -> None:
    outside = base / "fuera"
    outside.mkdir()
    (outside / "valioso").write_text("sigue aquí", encoding="utf-8")
    session = bench.session()
    prepared = bench.workspace.prepare(session)
    bench.claude(prepared, f"ln -s '{outside}' enlace; ln -s '{outside}/valioso' .git/hooks")
    bench.claude(prepared, f"ln -s '{outside}' '{prepared.delivery}/enlace'")
    bench.close(session)
    prepared = bench.workspace.prepare(bench.session())
    assert (outside / "valioso").read_text(encoding="utf-8") == "sigue aquí"
    assert not (prepared.clone / "enlace").exists()

    # Tampoco si lo que está en el sitio del clon es un enlace entero.
    bench.workspace._remove(prepared.clone)
    prepared.clone.symlink_to(outside)
    bench.workspace._remove(prepared.clone)
    assert not os.path.lexists(prepared.clone)
    assert (outside / "valioso").exists()


@pytest.mark.parametrize("name", ["claude", "entrada", "entrega", "espejo.git"])
def test_un_directorio_que_es_un_enlace_no_se_usa(bench: Bench, base: Path, name: str) -> None:
    outside = base / "fuera"
    outside.mkdir()
    bench.root.mkdir()
    (bench.root / name).symlink_to(outside)
    with pytest.raises(AnalystError, match="no es un directorio"):
        bench.workspace.prepare(AnalystSession("an-00000000", SessionRequest(1, 1.0)))
    assert list(outside.iterdir()) == []


def test_un_identificador_raro_no_llega_a_ser_una_ruta(bench: Bench) -> None:
    with pytest.raises(AnalystError, match="identificador"):
        bench.workspace.prepare(AnalystSession("../fuera", SessionRequest(1, 1.0)))
    assert not bench.root.exists()


def test_sin_origen_el_motivo_se_entiende_y_no_lleva_credenciales(base: Path) -> None:
    def _prepare(url: str) -> str:
        workspace = GitWorkspace(
            Layout(base / "analista"),
            repo="x/y",
            runs=MemoryEvalRunStore(),
            sessions=InMemoryAnalystStore(),
            url=url,
        )
        with pytest.raises(AnalystError) as caught:
            workspace.prepare(AnalystSession("an-00000000", SessionRequest(1, 1.0)))
        return str(caught.value)

    assert "git fetch en el espejo falló" in _prepare(str(base / "no-existe"))
    assert "ficha" not in module._failure("git", "fatal: https://ficha@github.com/x: no")
    # Sin `url`, el repo público y sin token.
    default = GitWorkspace(
        Layout(base), repo="x/y", runs=MemoryEvalRunStore(), sessions=InMemoryAnalystStore()
    )
    assert default._url == "https://github.com/x/y.git"


def test_el_servicio_solo_ejecuta_git_en_su_espejo(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Todo lo demás pasa por `run_as_claude`, que baja de usuario."""
    places: list[Path] = []
    real = module.subprocess.run

    def _spy(argv: list[str], **kwargs: Any) -> Any:
        if kwargs.get("preexec_fn", "propia") == "propia":
            places.append(Path(kwargs["cwd"]))
            assert not {"DATABASE_URL", "ANALYST_GITHUB_TOKEN"} & set(kwargs["env"])
        else:
            assert Path(kwargs["cwd"]) == bench.root
        return real(argv, **kwargs)

    monkeypatch.setenv("ANALYST_GITHUB_TOKEN", "ficha")
    monkeypatch.setattr(module.subprocess, "run", _spy)
    prepared = bench.workspace.prepare(bench.session())
    bench.workspace.bundle(prepared)
    assert set(places) == {bench.root / "espejo.git"}


# --- La rama que sale ---------------------------------------------------------------------


def test_sin_commits_nuevos_no_hay_bundle(bench: Bench) -> None:
    prepared = bench.workspace.prepare(bench.session())
    bench.claude(prepared, "echo sin-commit > suelto")
    assert bench.workspace.bundle(prepared) is None


def test_el_bundle_lleva_solo_la_rama_desde_la_base(bench: Bench) -> None:
    prepared = bench.workspace.prepare(bench.session())
    bench.claude(prepared, "echo x > nuevo && git add nuevo && git commit -qm nuevo")
    bench.claude(prepared, "git branch otra")
    path = bench.workspace.bundle(prepared)
    assert path == prepared.inputs / BUNDLE_FILE
    assert path.stat().st_mode & 0o777 == 0o600
    assert path.stat().st_uid == os.geteuid()
    assert list(prepared.delivery.iterdir()) == []
    head = _clone_git(prepared, "rev-parse", "HEAD")
    assert _git(bench.origin, "bundle", "list-heads", str(path)) == (
        f"{head} refs/heads/{prepared.branch}"
    )
    # Un repo con la base lo importa entero.
    _git(bench.origin, "fetch", "-q", str(path), f"{prepared.branch}:recibida")
    assert _git(bench.origin, "rev-list", "--count", "main..recibida") == "1"
    # Y se puede volver a pedir.
    assert bench.workspace.bundle(prepared) == path


def test_si_claude_borra_su_rama_se_dice(bench: Bench) -> None:
    prepared = bench.workspace.prepare(bench.session())
    bench.claude(prepared, f"git switch -q -c otra && git branch -q -D '{prepared.branch}'")
    with pytest.raises(AnalystError, match="no está en el clon"):
        bench.workspace.bundle(prepared)


@pytest.mark.parametrize("trick", ["enlace", "enlace duro", "tubería", "directorio", "nada"])
def test_no_se_recoge_lo_que_no_es_un_fichero_corriente(base: Path, trick: str) -> None:
    secret = base / "secreto"
    secret.write_text("no sale", encoding="utf-8")
    delivery = base / "entrega"
    delivery.mkdir()
    planted = delivery / "x.bundle"
    if trick == "enlace":
        planted.symlink_to(secret)
    elif trick == "enlace duro":
        planted.hardlink_to(secret)
    elif trick == "tubería":
        os.mkfifo(planted)
    elif trick == "directorio":
        planted.mkdir()
    with pytest.raises(AnalystError):
        module._collect(delivery, "x.bundle", base / "salida")
    assert not (base / "salida").exists()
    link = base / "carpeta"
    link.symlink_to(delivery)
    with pytest.raises(AnalystError, match="no es un directorio"):
        module._collect(link, "x.bundle", base / "salida")


def test_un_bundle_enorme_no_se_queda(base: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "BUNDLE_MAX_BYTES", 10)
    (base / "x").write_bytes(b"0" * 10)
    module._collect(base, "x", base / "salida")
    assert (base / "salida").read_bytes() == b"0" * 10
    (base / "x").write_bytes(b"0" * 11)
    with pytest.raises(AnalystError, match="pasa de"):
        module._collect(base, "x", base / "salida")
    assert not (base / "salida").exists()


# --- Las mediciones ------------------------------------------------------------------------

# Un número que solo está en lo que no debe salir.
_HIDDEN = 987_654
_REPORT: dict[str, Any] = {
    "case": "s-uno",
    "mode": "replay",
    "criterion": 2,
    "counts": {"tp": 3, "fp": 1, "fp_labeled": 1, "apartados": _HIDDEN},
    "metrics": {"recall": 0.75, "precision": 0.6, "recall_by_subset": {"correctness": 0.75}},
    "usage": {"prompt": 100, "completion": 10},
    "matched": ("s1", "s2"),
    "missing": ("s4",),
    "moments": {"merged": {"tp": 3, "recall": 0.75}, "apartados": {"tp": _HIDDEN}},
    "by_role": {
        "correctness": {
            "labels": 4,
            "scored": True,
            "calls": 2,
            "tokens": 110,
            "merged": {"findings": 4, "tp": 3, "tp_any": 3, "fp": 1, "fp_labeled": 1},
        }
    },
    "heldout": {"recall": _HIDDEN},
}


def _open_run(bench: Bench, cases: list[str], **fields: Any) -> str:
    config = {"name": "grafo", "roster": ["correctness"], "secreto": str(_HIDDEN)}
    return bench.runs.open_run(
        **{
            "mode": "replay",
            "origin": "cli",
            "command": "eval",
            "config": config,
            "guide_hash": "",
            "cells": [(case, "grafo", "") for case in cases],
            "commit": "c" * 40,
            **fields,
        }
    )


def _run(bench: Bench, cases: list[str], **cell: Any) -> str:
    run_id = _open_run(bench, cases)
    for case in cases:
        bench.runs.close_cell(
            run_id,
            case_name=case,
            config_name="grafo",
            **{
                "report": _REPORT,
                "attribution": [{"id": "s4", "cause": "verificador", "detail": "verify: h1"}],
                "trace": {"state": "completa", "nodes": [{"name": "merge", "output": "hallazgos"}]},
                "dial_snapshot": {"repo_profile": f"cliente-{_HIDDEN}"},
                **cell,
            },
        )
    return run_id


def _inputs(bench: Bench, **request: Any) -> tuple[Prepared, dict[str, dict[str, Any]]]:
    prepared = bench.workspace.prepare(bench.session(**request))
    names = (
        exports.RUN_FILE,
        exports.PREVIOUS_FILE,
        exports.SESSIONS_FILE,
        exports.REQUEST_FILE,
    )
    assert {path.name for path in prepared.inputs.iterdir()} == set(names)
    return prepared, {name: _read(prepared, name) for name in names}


def test_las_mediciones_llegan_explicadas_y_no_se_pueden_cambiar(bench: Bench) -> None:
    prepared, files = _inputs(bench, node="verifier", max_calls=40)
    for name, body in files.items():
        assert len(body["que_es"]) > 40
        assert (prepared.inputs / name).stat().st_mode & 0o777 == 0o444
    assert files["corrida.json"]["corrida"] is None
    assert files["anteriores.json"]["corridas"] == []
    assert files["sesiones.json"]["sesiones"] == []
    request = files["peticion.json"]
    assert request["nodo"] == "verifier"
    assert request["tope_llamadas"] == 40
    assert request["tope_segundos"] == 3600.0
    assert request["commit_base"] == prepared.base_sha


def test_se_parte_de_la_ultima_cerrada_o_de_la_pedida(bench: Bench) -> None:
    oldest = _run(bench, ["s-uno"])
    middle = _run(bench, ["s-uno", "s-dos"])
    newest = _run(bench, ["s-dos"])
    _open_run(bench, ["s-uno"])  # sin cerrar: no cuenta

    prepared, files = _inputs(bench)
    assert files["corrida.json"]["corrida"]["id"] == newest
    assert files["peticion.json"]["corrida"] == newest
    assert [run["id"] for run in files["anteriores.json"]["corridas"]] == [middle, oldest]
    assert files["anteriores.json"]["corridas"][1]["cells"] == [
        {
            "case": "s-uno",
            "config": "grafo",
            "verdict": "",
            "invalid": "",
            "recall": 0.75,
            "precision": 0.6,
            "fp_labeled": 1,
        }
    ]
    bench.close(bench.sessions.list_sessions()[0])

    _prepared, files = _inputs(bench, run_id=middle)
    run = files["corrida.json"]["corrida"]
    assert run["id"] == middle
    # «Anterior» es a la corrida de partida: la posterior no entra.
    assert [item["id"] for item in files["anteriores.json"]["corridas"]] == [oldest]
    [_dos, uno] = run["cells"][::-1] if run["cells"][0]["case"] == "s-uno" else run["cells"]
    assert uno["report"]["matched"] == ["s1", "s2"]
    assert uno["attribution"] == [{"id": "s4", "cause": "verificador", "detail": "verify: h1"}]
    assert uno["trace"][0]["output"] == "hallazgos"
    assert run["by_role"]["correctness"]["labels"] == 8


@pytest.mark.parametrize("wanted", ["no existe", "abierta", "apartada"])
def test_una_corrida_que_no_sirve_no_arranca_la_sesion(bench: Bench, wanted: str) -> None:
    run_id = {
        "no existe": lambda: "ev-00000000",
        "abierta": lambda: _open_run(bench, ["s-uno"]),
        "apartada": lambda: _run(bench, ["caso-escondido"]),
    }[wanted]()
    with pytest.raises(AnalystError, match="corrida") as caught:
        bench.workspace.prepare(bench.session(run_id=run_id))
    assert "caso-escondido" not in str(caught.value)


def test_de_los_casos_apartados_no_sale_nada(bench: Bench) -> None:
    """Aunque una corrida los tuviera: ni nombre, ni cifra, ni conclusión."""
    hidden_report = json.loads(json.dumps(_REPORT))
    hidden_report["counts"]["tp"] = _HIDDEN
    hidden_report["by_role"]["correctness"]["tokens"] = _HIDDEN
    # Una de las anteriores solo mide el apartado; otra lo mezcla con uno visto.
    _run(bench, ["caso-escondido"], report=hidden_report)
    for _ in range(2):
        mixed = _open_run(bench, ["s-uno", "caso-escondido"])
        bench.runs.close_cell(mixed, case_name="s-uno", config_name="grafo", report=_REPORT)
        bench.runs.close_cell(
            mixed,
            case_name="caso-escondido",
            config_name="grafo",
            report=hidden_report,
            gates=[{"code": "trampa", "detail": f"caso-escondido {_HIDDEN}"}],
            verdict="empeora",
        )
    prepared, files = _inputs(bench)
    text = "".join(path.read_text(encoding="utf-8") for path in prepared.inputs.iterdir())
    assert "escondido" not in text
    assert str(_HIDDEN) not in text
    run = files["corrida.json"]["corrida"]
    # La guardada era `compuertas`, por el apartado: se calcula con lo que se ve.
    stored = bench.runs.get(mixed)
    assert stored is not None and stored.conclusion == "compuertas"
    assert run["conclusion"] == "base"
    assert run["by_role"]["correctness"]["tokens"] == 110
    assert len(files["anteriores.json"]["corridas"]) == 1


def test_un_campo_nuevo_del_informe_se_clasifica_antes_de_salir() -> None:
    """Si `Report` gana un campo, alguien decide aquí si Claude lo ve."""
    from agent_review.eval_score import _modules

    harness, _banco = _modules()
    exported = set(exports._report(_REPORT))
    left_out = {"case", "fingerprints", "cache", "cache_by_batch"}
    assert {field.name for field in dataclasses.fields(harness.Report)} == exported | left_out


def test_la_memoria_dice_que_se_probo_y_si_acabo_en_pr(bench: Bench) -> None:
    tried = [{"node": "verifier", "hypothesis": "lee poco", "result": "empeora", "juez": "0.9"}]
    hidden = {"report": "INFORME", "summary": "RESUMEN", "pr_url": "https://pr/URL"}
    failed = bench.session(node="verifier")
    bench.close(failed, FAILED, tried=tried, error="ERROR", **hidden)
    empty = bench.session()
    bench.close(empty, FAILED)
    done = bench.session()
    # De lo que dijo el `juez` solo sale si la aceptó (D7).
    verdict = {"verdict": "empeora", "reason": "MOTIVO", "held": {"current": {"recall": 0.123}}}
    bench.close(done, DONE, tried=tried, verdict=verdict, **hidden)

    prepared, files = _inputs(bench)
    memory = files["sesiones.json"]["sesiones"]
    assert [(item["sesion"], item["acabo_en_pr"]) for item in memory] == [
        (done.id, True),
        (failed.id, False),
    ]
    assert [item["aceptada"] for item in memory] == [False, None]
    assert memory[1]["nodo_pedido"] == "verifier"
    assert memory[1]["probado"] == [
        {"nodo": "verifier", "hipotesis": "lee poco", "resultado": "empeora"}
    ]
    text = (prepared.inputs / "sesiones.json").read_text(encoding="utf-8")
    for word in ("INFORME", "RESUMEN", "ERROR", "URL", "juez", "MOTIVO", "0.123"):
        assert word not in text


@pytest.mark.parametrize(
    ("verdict", "aceptada"),
    [
        ("mejora", True),
        ("empeora", False),
        ("no concluyente", False),
        # No llegó a saberlo: no es un rechazo.
        ("muestra insuficiente", None),
        ("invalida", None),
        ("no juzgada", None),
    ],
)
def test_lo_que_el_juez_no_pudo_medir_no_consta_como_rechazado(
    bench: Bench, verdict: str, aceptada: bool | None
) -> None:
    tried = [{"node": "verifier", "hypothesis": "lee poco", "result": "mejora"}]
    bench.close(bench.session(), DONE, tried=tried, verdict={"verdict": verdict})
    _, files = _inputs(bench)
    assert [item["aceptada"] for item in files["sesiones.json"]["sesiones"]] == [aceptada]


def test_si_las_mediciones_no_se_leen_el_motivo_no_copia_el_error(
    bench: Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _down() -> list[dict[str, object]]:
        raise RuntimeError("postgresql://alguien:clave@base")

    monkeypatch.setattr(bench.runs, "list_runs", _down)
    with pytest.raises(AnalystError, match="mediciones") as caught:
        bench.workspace.prepare(bench.session())
    assert "clave" not in str(caught.value)


# --- Con dos usuarios de verdad ----------------------------------------------------------------


@_root
def test_root_claude_no_escribe_en_lo_de_root_ni_lee_el_espejo(bench: Bench) -> None:
    prepared = bench.workspace.prepare(bench.session())
    bench.claude(prepared, f"cat '{prepared.inputs}/corrida.json' > /dev/null")
    for attempt in (
        f"echo x > '{prepared.inputs}/corrida.json'",
        f"rm -f '{prepared.inputs}/corrida.json'",
        f"mv '{prepared.clone}' '{bench.root}/otro'",
        f"mv '{prepared.delivery}' '{prepared.delivery}-otro'",
        f"ls '{bench.root}/espejo.git'",
    ):
        with pytest.raises(AssertionError):
            bench.claude(prepared, attempt)
    owner = pwd.getpwnam(CLAUDE_USER).pw_uid
    for path in (prepared.clone, prepared.clone / ".git" / "config", prepared.delivery):
        assert path.stat().st_uid == owner


@_root
def test_root_nada_del_clon_corre_como_root(bench: Bench) -> None:
    """La configuración del clon ejecuta órdenes: tienen que correr como Claude."""
    first = bench.session()
    prepared = bench.workspace.prepare(first)
    trace = f"{prepared.delivery}/quien"
    bench.claude(
        prepared,
        f"""
        printf '#!/bin/sh\\nid -u >> {trace}\\nexit 1\\n' > "$HOME/espia"
        chmod 755 "$HOME/espia"
        git config core.fsmonitor "$HOME/espia"
        git config core.hooksPath "$HOME"
        ln -s espia "$HOME/reference-transaction"
        git status > /dev/null; echo x > nuevo; git add nuevo
        git -c core.hooksPath=/dev/null commit -qm nuevo
        chmod 700 '{prepared.delivery}'
        """,
    )
    assert bench.workspace.bundle(prepared) is not None
    owner = str(pwd.getpwnam(CLAUDE_USER).pw_uid)
    assert set(Path(trace).read_text(encoding="utf-8").split()) == {owner}


@_root
def test_root_borra_un_arbol_hostil(bench: Bench, base: Path) -> None:
    outside = base / "fuera"
    outside.mkdir()
    (outside / "valioso").write_text("sigue", encoding="utf-8")
    first = bench.session()
    prepared = bench.workspace.prepare(first)
    bench.claude(
        prepared,
        f"""
        ln -s '{outside}' enlace
        rm -rf "$HOME/.config"; ln -s '{outside}' "$HOME/.config"
        mkdir cerrado; echo x > cerrado/x; chmod 000 cerrado
        python3 -c 'import os
for _ in range(3000):
    os.mkdir("d"); os.chdir("d")'
        chmod 700 .
        """,
    )
    bench.close(first)
    prepared = bench.workspace.prepare(bench.session())
    assert (outside / "valioso").read_text(encoding="utf-8") == "sigue"
    assert {path.name for path in prepared.clone.iterdir()} == {".git", "README.md", "tests"}


@_root
def test_un_home_sin_permisos_no_bloquea_la_sesion_siguiente(bench: Bench) -> None:
    # Lo dejó un `make ci` real: un test cierra una carpeta en su temporal y `rm` no la
    # puede vaciar. Sin arreglo, ninguna sesión posterior llegaba a empezar.
    first = bench.session()
    prepared = bench.workspace.prepare(first)
    bench.claude(
        prepared,
        """
        mkdir -p "$HOME/tmp/cerrada" "$HOME/.config/git/cerrada"
        echo x > "$HOME/tmp/cerrada/x"; echo x > "$HOME/.config/git/cerrada/x"
        chmod 000 "$HOME/tmp/cerrada" "$HOME/.config/git/cerrada" "$HOME/.config" "$HOME"
        """,
    )
    bench.close(first)
    prepared = bench.workspace.prepare(bench.session())
    bench.claude(prepared, 'test -z "$(ls -A "$HOME/tmp")" && test ! -e "$HOME/.config/git"')


# --- Si la base ha cambiado desde la medida (AN16) --------------------------------------


@pytest.mark.parametrize(
    ("path", "cambia"),
    [
        ("docs/nota.md", False),
        ("escritorio/src/x.ts", False),
        ("src/agent_review/graph.py", True),
        ("tests/eval/gold/s-uno/labels.yaml", True),
    ],
)
def test_main_solo_cuenta_como_cambiado_si_toca_la_medida(
    bench: Bench, path: str, cambia: bool
) -> None:
    prepared = bench.workspace.prepare(bench.session())
    assert not bench.workspace.moved(prepared.base_sha)
    _commit(bench.origin, path, "otra cosa\n")
    assert bench.workspace.moved(prepared.base_sha) is cambia


def test_sin_commit_de_partida_no_se_da_por_bueno(bench: Bench) -> None:
    with pytest.raises(AnalystError, match="de qué commit"):
        bench.workspace.moved("")
