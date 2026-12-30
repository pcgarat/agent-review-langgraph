"""La comprobación de la rama (090 AN9), con git de verdad en repos temporales."""

from __future__ import annotations

import base64
import os
import subprocess
from collections.abc import Callable
from pathlib import Path
from urllib.parse import quote

import pytest

from agent_review.analyst import guard as module
from agent_review.analyst.guard import (
    MEASURE_FILES,
    BranchGuard,
    SecretScanner,
    checked_ref,
    has_credential,
    is_protected,
    run_git,
    scrub,
)
from agent_review.analyst.layout import Layout
from agent_review.analyst.model import (
    AnalystError,
    AnalystSession,
    GuardResult,
    SessionRequest,
    branch_of,
)
from agent_review.analyst.ports import Guard, Prepared

_ROOT = Path(__file__).resolve().parents[1]
_SESSION = "an-0123abcd"
# Por partes: ningún escáner los toma por reales. El primero no tiene forma conocida.
_SECRET = "valor/" + "muy+secreto_" + "J8k2Qw9z" + "Lm4"
_GITHUB = "gh" + "p_" + "A1b2" * 9


class _Repos:
    """El espejo de root, el clon de Claude y el bundle que entrega."""

    def __init__(self, tmp_path: Path) -> None:
        self.layout = Layout(tmp_path / "analista")
        self.clone = self.layout.clone
        self.clone.mkdir(parents=True)
        self.git("init", "-q", "-b", "main")
        self.write("README.md", "hola\n")
        self.write("src/agent_review/graph/build.py", "NODO = 1\n")
        self.write("src/agent_review/eval_runs.py", "RUIDO = 1\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "inicio")
        self.base = self.sha()
        subprocess.run(
            ["git", "clone", "-q", "--bare", str(self.clone), str(self.layout.mirror)], check=True
        )
        self.branch = branch_of(_SESSION)
        self.git("checkout", "-q", "-b", self.branch)
        self.session = AnalystSession(
            id=_SESSION, request=SessionRequest(max_calls=1, timeout_s=1.0)
        )
        self.file = tmp_path / "rama.bundle"

    def git(self, *args: str) -> str:
        done = subprocess.run(
            ["git", "-C", str(self.clone), *args], check=True, capture_output=True, text=True
        )
        return done.stdout.strip()

    def sha(self, ref: str = "HEAD") -> str:
        return self.git("rev-parse", ref)

    def write(self, path: str, content: str | bytes) -> None:
        target = self.clone / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode() if isinstance(content, str) else content)

    def commit(self, message: str = "cambio") -> str:
        self.git("add", "-A", "-f")
        self.git("commit", "-q", "--allow-empty", "-m", message)
        return self.sha()

    def change(self, path: str, content: str | bytes, message: str = "cambio") -> str:
        self.write(path, content)
        return self.commit(message)

    def bundle(self, *refs: str) -> Path:
        self.git("bundle", "create", "-q", str(self.file), *(refs or (f"main..{self.branch}",)))
        return self.file

    def check(self, bundle: Path | None = None) -> tuple[GuardResult, str]:
        guard = BranchGuard(self.layout)
        assert isinstance(guard, Guard)
        prepared = Prepared(
            clone=self.clone,
            inputs=self.layout.inputs(_SESSION),
            delivery=self.layout.delivery(_SESSION),
            branch=self.branch,
            base_sha=self.base,
        )
        return guard.check(
            self.session, prepared, bundle or self.bundle(), [_SECRET, "corto", _GITHUB]
        )

    def blocked(self) -> str:
        """Los motivos, que nunca llevan un secreto."""
        text = "\n".join(self.check()[0].blocked)
        assert _SECRET not in text and _GITHUB not in text
        return text


@pytest.fixture
def repos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Repos:
    for name, value in {
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_SYSTEM": "/dev/null",
        "GIT_AUTHOR_NAME": "Claude",
        "GIT_AUTHOR_EMAIL": "claude@example.com",
        "GIT_COMMITTER_NAME": "Claude",
        "GIT_COMMITTER_EMAIL": "claude@example.com",
    }.items():
        monkeypatch.setenv(name, value)
    return _Repos(tmp_path)


def test_una_rama_limpia_pasa(repos: _Repos) -> None:
    repos.change("tests/eval/candidatas/verificador.yaml", "guias: {}\n")
    head = repos.change("src/agent_review/graph/build.py", "NODO = 2\n")
    result, sha = repos.check()
    assert sha == head
    assert result == GuardResult(
        files=("src/agent_review/graph/build.py", "tests/eval/candidatas/verificador.yaml")
    )
    marca = run_git(repos.layout.outbox, "rev-parse", checked_ref(_SESSION))
    assert marca.out.decode().strip() == head


def test_repetir_la_comprobacion_da_lo_mismo(repos: _Repos) -> None:
    repos.change("a.txt", "uno\n")
    assert repos.check() == repos.check()


def test_vale_un_bundle_que_nombra_head(repos: _Repos) -> None:
    head = repos.change("a.txt", "uno\n")
    assert repos.check(repos.bundle("main..HEAD"))[1] == head


# --- Secretos por su valor -------------------------------------------------


def _en_base64_partido(secret: str) -> str:
    text = base64.b64encode(b"x" + secret.encode() + b"yz").decode()
    return "\n".join(text[i : i + 10] for i in range(0, len(text), 10))


@pytest.mark.parametrize(
    "forma",
    [
        str,
        lambda s: base64.b64encode(s.encode()).decode(),
        lambda s: base64.urlsafe_b64encode(b"ab" + s.encode()).decode(),
        _en_base64_partido,
        lambda s: s.encode().hex(),
        lambda s: s.encode().hex(" ").upper(),
        lambda s: "".join(f"\\x{b:02x}" for b in s.encode()),
        lambda s: ", ".join(f"0x{b:02X}" for b in s.encode()),
        lambda s: quote(s, safe=""),
        lambda s: "".join(f"%{b:02x}" for b in s.encode()),
        lambda s: f'"{s[:9]}" + "{s[9:20]}" + "{s[20:]}"',
    ],
)
def test_un_secreto_conocido_bloquea_en_cualquier_forma(
    repos: _Repos, forma: Callable[[str], str]
) -> None:
    sha = repos.change("notas.py", f"X = 1\n{forma(_SECRET)}\n")
    assert repos.blocked() == f"{sha[:12]}: notas.py: lleva un secreto"


def test_un_secreto_bloqueado_quita_la_marca(repos: _Repos) -> None:
    repos.change("a.txt", "uno\n")
    repos.check()
    repos.change("a.txt", _SECRET)
    assert repos.blocked()
    marca = run_git(repos.layout.outbox, "rev-parse", "--verify", checked_ref(_SESSION))
    assert marca.code != 0


def test_un_secreto_que_se_quita_despues_tambien_bloquea(repos: _Repos) -> None:
    sha = repos.change("notas.txt", _SECRET)
    repos.git("rm", "-q", "notas.txt")
    repos.commit("limpio")
    assert repos.blocked().startswith(sha[:12])


def test_un_secreto_en_el_mensaje_bloquea(repos: _Repos) -> None:
    repos.change("a.txt", "uno\n", message=f"arreglo\n\n{_SECRET}")
    assert "el mensaje o el autor" in repos.blocked()


def test_un_secreto_en_el_autor_bloquea(repos: _Repos, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GIT_AUTHOR_NAME", _SECRET.encode().hex())
    repos.change("a.txt", "uno\n")
    assert "el mensaje o el autor" in repos.blocked()


def test_un_secreto_en_el_nombre_no_se_repite_en_el_motivo(repos: _Repos) -> None:
    nombre = _SECRET.encode().hex()
    repos.change(f"src/{nombre}.py", "x = 1\n")
    result, _ = repos.check()
    assert "un nombre de fichero lleva" in result.blocked[0]
    assert nombre not in repr(result)


def test_un_gitattributes_no_esconde_el_contenido(repos: _Repos) -> None:
    """Con `-diff`, `git diff` diría «Binary files differ» y nada más."""
    repos.write(".gitattributes", "*.txt -diff -text binary\n")
    repos.change("notas.txt", _SECRET)
    assert "notas.txt: lleva un secreto" in repos.blocked()


def test_lo_que_ya_estaba_en_main_no_bloquea(tmp_path: Path, repos: _Repos) -> None:
    ejemplo = f"token = {_GITHUB}\n"
    repos.git("checkout", "-q", "main")
    repos.base = repos.change("ejemplo.txt", ejemplo)
    repos.git("push", "-q", str(repos.layout.mirror), "main")
    repos.git("checkout", "-q", "-B", repos.branch)
    repos.change("ejemplo.txt", ejemplo + "otra línea\n")
    assert repos.check()[0].blocked == ()


def test_un_secreto_corto_no_casa_con_cualquier_texto() -> None:
    assert not SecretScanner(["corto", "", "  "]).found(b"un texto corto")


# --- Credenciales por su forma ---------------------------------------------

_CREDENCIALES = [
    "sk-" + "ant-" + "api03-abcdef",
    "sk-" + "proj-" + "a1B2" * 8,
    "sk-" + "a1B2c3D4" * 4,
    _GITHUB.replace("A1", "Z9"),
    "github" + "_pat_" + "11AAAA" * 5,
    "AK" + "IA" + "ABCDEFGH12345678",
    "-----BEGIN " + "OPENSSH " + "PRIVATE KEY-----",
    "-----BEGIN " + "PRIVATE KEY-----",
    "AGE-" + "SECRET-KEY-1" + "QPZRY9X8" * 5,
    "eyJ" + "hbGciOiJIUzI1" + ".eyJ" + "zdWIiOiIxMjM0" + "." + "c2lnbmF0dXJh",
]


@pytest.mark.parametrize("credencial", _CREDENCIALES)
def test_algo_con_forma_de_credencial_bloquea(repos: _Repos, credencial: str) -> None:
    repos.change("conf.txt", f"clave: {credencial}\n")
    blocked = repos.blocked()
    assert "con forma de credencial" in blocked
    assert credencial not in blocked
    assert scrub(credencial, []) != credencial


@pytest.mark.parametrize(
    "texto",
    [
        "task-1234567890-abcdefghijklmnop",
        "sk-folding-cube-container-grande",
        "ghp_ y sk- son prefijos",
        "BEGIN PUBLIC KEY",
    ],
)
def test_un_texto_normal_no_parece_una_credencial(texto: str) -> None:
    assert not has_credential(texto.encode())


# --- Rutas y objetos que no salen ------------------------------------------


def test_un_workflow_bloquea_y_ademas_es_protegido(repos: _Repos) -> None:
    repos.change(".github/workflows/ci.yml", "on: push\n")
    result, _ = repos.check()
    assert "workflow" in result.blocked[0]
    assert result.protected == (".github/workflows/ci.yml",)


@pytest.mark.parametrize(
    "destino", ["/etc/passwd", "../fuera", "a/../../fuera", "../.git/config", ".git/config"]
)
def test_un_enlace_que_sale_del_repo_bloquea(repos: _Repos, destino: str) -> None:
    (repos.clone / "src/enlace").symlink_to(destino)
    if destino == "../fuera":
        (repos.clone / "src/enlace").unlink()
        (repos.clone / "enlace").symlink_to(destino)
    repos.commit()
    assert "enlace que sale del repositorio" in repos.blocked()


def test_un_enlace_de_dentro_pasa_pero_lo_ve_una_persona(repos: _Repos) -> None:
    (repos.clone / "src/agent_review/leeme").symlink_to("../../README.md")
    repos.commit()
    result, _ = repos.check()
    assert result.blocked == ()
    assert result.protected == ("src/agent_review/leeme",)


def test_un_submodulo_bloquea(repos: _Repos) -> None:
    repos.git("update-index", "--add", "--cacheinfo", f"160000,{'b' * 40},vendido")
    repos.git("commit", "-q", "-m", "submódulo")
    assert "vendido: es un submódulo" in repos.blocked()


def test_un_binario_bloquea(repos: _Repos) -> None:
    repos.write("a.bin", b"\0\1\2")
    repos.change("latin.txt", "añadido".encode("latin-1"))
    blocked = repos.blocked()
    assert "a.bin: es binario" in blocked and "latin.txt: es binario" in blocked


def test_un_fichero_enorme_bloquea(repos: _Repos, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "MAX_FILE_BYTES", 100)
    repos.change("grande.txt", "x" * 101)
    assert "grande.txt: pasa de 100 bytes" in repos.blocked()


@pytest.mark.parametrize(
    ("tope", "valor", "motivo"),
    [
        ("MAX_COMMITS", 1, "pasa de 1 commits"),
        ("MAX_CHANGES", 1, "más de 1 ficheros"),
        ("MAX_TOTAL_BYTES", 5, "demasiado contenido"),
    ],
)
def test_una_rama_desmedida_bloquea(
    repos: _Repos, monkeypatch: pytest.MonkeyPatch, tope: str, valor: int, motivo: str
) -> None:
    monkeypatch.setattr(module, tope, valor)
    repos.change("a.txt", "uno dos tres\n")
    repos.change("b.txt", "uno dos tres\n")
    assert motivo in repos.blocked()


def test_un_nombre_con_control_bloquea_y_se_ensena_escapado(repos: _Repos) -> None:
    repos.change("a\nb.txt", "uno\n")
    (Path(os.fsdecode(os.fsencode(repos.clone) + b"/mal\xff.txt"))).write_text("x")
    repos.commit()
    result, _ = repos.check()
    assert len(result.blocked) == 2
    assert result.files == ("a\\u000ab.txt", "mal\\xff.txt")


# --- Historia --------------------------------------------------------------


def test_un_merge_bloquea(repos: _Repos) -> None:
    repos.git("checkout", "-q", "-b", "otra")
    repos.change("b.txt", "dos\n")
    repos.git("checkout", "-q", repos.branch)
    repos.change("a.txt", "uno\n")
    repos.git("merge", "-q", "--no-ff", "-m", "merge", "otra")
    assert "es un merge" in repos.blocked()


def test_una_rama_que_no_sale_de_la_base_bloquea(repos: _Repos) -> None:
    repos.git("checkout", "-q", "--orphan", "nueva")
    repos.commit("sin padre")
    repos.git("branch", "-f", repos.branch, "nueva")
    assert "no desciende" in "\n".join(repos.check(repos.bundle(repos.branch))[0].blocked)


# --- El bundle -------------------------------------------------------------


def test_dos_refs_no_valen(repos: _Repos) -> None:
    repos.change("a.txt", "uno\n")
    repos.git("branch", "otra")
    with pytest.raises(AnalystError, match="trae 2 refs"):
        repos.check(repos.bundle(f"main..{repos.branch}", "otra"))


def test_otra_rama_no_vale(repos: _Repos) -> None:
    repos.change("a.txt", "uno\n")
    repos.git("branch", "otra")
    with pytest.raises(AnalystError, match="no trae la rama"):
        repos.check(repos.bundle("main..otra"))


def test_algo_que_no_es_un_bundle_no_vale(repos: _Repos) -> None:
    repos.file.write_text("de todo menos un bundle")
    with pytest.raises(AnalystError, match="no es un bundle"):
        repos.check(repos.file)


def test_un_bundle_que_es_un_enlace_no_se_abre(repos: _Repos, tmp_path: Path) -> None:
    repos.change("a.txt", "uno\n")
    enlace = tmp_path / "enlace.bundle"
    enlace.symlink_to(repos.bundle())
    with pytest.raises(AnalystError, match="no se pudo abrir"):
        repos.check(enlace)
    duro = tmp_path / "duro.bundle"
    os.link(repos.file, duro)
    with pytest.raises(AnalystError, match="corriente"):
        repos.check(duro)


def test_una_base_que_no_esta_en_el_espejo_no_vale(repos: _Repos) -> None:
    repos.change("a.txt", "uno\n")
    repos.base = "c" * 40
    with pytest.raises(AnalystError, match="no está en el espejo"):
        repos.check()


def test_nada_de_claude_se_ejecuta(
    repos: _Repos, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Hooks, filtros y drivers del clon, y la configuración global del entorno."""
    marca = tmp_path / "ejecutado"
    trampa = tmp_path / "trampa.sh"
    trampa.write_text(f"#!/bin/sh\ntouch {marca}\ncat\n")
    trampa.chmod(0o755)
    repos.write(".gitattributes", "*.txt diff=mal filter=mal\n")
    repos.change("a.txt", "uno\n")
    repos.bundle()
    ajena = tmp_path / "gitconfig"
    ajena.write_text(
        f'[diff "mal"]\n\ttextconv = {trampa}\n\tcommand = {trampa}\n'
        f'[filter "mal"]\n\tsmudge = {trampa}\n\tclean = {trampa}\n'
        f"[core]\n\tfsmonitor = {trampa}\n\thooksPath = {tmp_path}\n"
        f"[diff]\n\texternal = {trampa}\n"
    )
    for hook in ("reference-transaction", "post-update", "pre-push"):
        (tmp_path / hook).write_bytes(trampa.read_bytes())
        (tmp_path / hook).chmod(0o755)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(ajena))
    monkeypatch.setenv("GIT_EXTERNAL_DIFF", str(trampa))
    result, _ = repos.check(repos.file)
    assert result.blocked == ()
    assert not marca.exists()


def test_git_se_corta_por_tiempo_y_por_salida(repos: _Repos) -> None:
    repos.change("a.txt", "uno\n")
    repos.check()
    with pytest.raises(AnalystError, match="demasiados datos"):
        run_git(repos.layout.outbox, "rev-list", "--all", limit=10)
    with pytest.raises(AnalystError, match="pasó de"):
        run_git(repos.layout.outbox, "espera", config=("alias.espera=!sleep 5",), timeout_s=0.1)


# --- Rutas protegidas ------------------------------------------------------


def test_tocar_el_examen_sale_pero_queda_protegido(repos: _Repos) -> None:
    repos.change("src/agent_review/eval_runs.py", "RUIDO = 0\n")
    result, _ = repos.check()
    assert result.blocked == ()
    assert result.protected == ("src/agent_review/eval_runs.py",)


def test_un_cambio_protegido_que_se_deshace_tambien_cuenta(repos: _Repos) -> None:
    repos.change("src/agent_review/eval_runs.py", "RUIDO = 0\n")
    repos.change("src/agent_review/eval_runs.py", "RUIDO = 1\n")
    assert repos.check()[0].protected == ("src/agent_review/eval_runs.py",)


def test_un_renombrado_cuenta_por_los_dos_lados(repos: _Repos) -> None:
    repos.git("mv", "src/agent_review/eval_runs.py", "src/agent_review/graph/ruido.py")
    repos.commit()
    result, _ = repos.check()
    assert result.protected == ("src/agent_review/eval_runs.py",)
    assert "src/agent_review/graph/ruido.py" in result.files


@pytest.mark.parametrize(
    "path",
    [
        *MEASURE_FILES,
        "tests/eval/gold/s-reembolso/labels.yaml",
        "tests/eval/gold/s-reembolso/recorded_completa.json",
        "tests/eval/candidatas/trampa.py",
        "tests/eval/candidatas/sub/otra.yaml",
        "src/agent_review/eval_nuevo.py",
        "src/agent_review/evalworker/main.py",
        "src/agent_review/analyst/guard.py",
        "src/agent_review/analyst/judge.py",
        "tests/test_analyst_guard.py",
        "tests/conftest.py",
        "src/yaml.py",
        ".agents/skills/afinar-grafo/SKILL.md",
        ".agents/skills/goldset/SKILL.md",
        ".claude/settings.json",
        ".cursor/rules/documentacion.mdc",
        "CLAUDE.md",
        ".github/workflows/ci.yml",
        "Makefile",
        "makefile",
        "pyproject.toml",
        "Dockerfile",
        "docker-compose.yml",
        "secrets/dev.env",
    ],
)
def test_ruta_protegida(path: str) -> None:
    assert is_protected(path)


@pytest.mark.parametrize(
    "path",
    [
        "tests/eval/candidatas/verificador.yaml",
        "src/agent_review/node_prompts.py",
        "src/agent_review/reviewer_prompts.py",
        "src/agent_review/graph/build.py",
        "src/agent_review/evaluador_de_otra_cosa.py",
        "src/agent_review/settings.py",
        "tests/test_graph.py",
        "docs/arquitectura.md",
    ],
)
def test_ruta_que_el_analista_puede_tocar(path: str) -> None:
    assert not is_protected(path)


def test_todo_lo_que_mide_esta_clasificado() -> None:
    """Un módulo `eval_*` o un fichero de medida nuevo obliga a decidir qué es."""
    medida = {p.relative_to(_ROOT).as_posix() for p in _ROOT.glob("src/agent_review/eval_*")}
    medida |= {
        p.relative_to(_ROOT).as_posix()
        for p in _ROOT.glob("tests/eval/*.py")
        if not p.name.startswith(("test_", "conftest"))
    }
    assert medida - set(MEASURE_FILES) == set(), "clasifícalo en guard.MEASURE_FILES"
    assert [p for p in MEASURE_FILES if not (_ROOT / p).is_file()] == []
