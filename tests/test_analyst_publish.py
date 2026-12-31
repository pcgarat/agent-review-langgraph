"""Push y PR del analista (090 AN9): un bare local y un GitHub simulado."""

from __future__ import annotations

import base64
import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest

from agent_review.analyst import publish as module
from agent_review.analyst.guard import GitOutput, checked_ref, run_git
from agent_review.analyst.layout import Layout
from agent_review.analyst.model import (
    AnalystError,
    AnalystSession,
    GuardResult,
    SessionCancelled,
    SessionRequest,
    Usage,
)
from agent_review.analyst.ports import Publisher
from agent_review.analyst.publish import GitHubPublisher, defuse, pr_body
from agent_review.analyst.verdict import GroupScore, Verdict, not_judged

_TOKEN = "gh" + "p_" + "T0k3n" * 7
_SECRET = "valor-" + "muy-secreto-" + "J8k2Qw9z"
_SESSION = "an-0123abcd"
_BRANCH = "analista/an-0123abcd"
_URL = "https://github.com/ana/repo/pull/7"
_Handler = Callable[[httpx.Request], httpx.Response]


class _World:
    """`salida.git` con una rama ya comprobada, y el remoto al que se sube."""

    def __init__(self, tmp_path: Path) -> None:
        self.layout = Layout(tmp_path / "analista")
        self.remote = tmp_path / "remoto.git"
        for bare in (self.layout.outbox, self.remote):
            bare.parent.mkdir(parents=True, exist_ok=True)
            _git(None, "init", "-q", "--bare", str(bare))
        self.head = self.commit()
        self.mark(self.head)
        self.requests: list[httpx.Request] = []
        self.session = AnalystSession(
            id=_SESSION,
            request=SessionRequest(max_calls=1, timeout_s=1.0),
            base_sha="a" * 40,
            head_sha=self.head,
            title="Mejora el verificador",
            summary="Resumen",
            report="Informe",
        )

    def commit(self, *parents: str, message: str = "uno") -> str:
        tree = _git(self.layout.outbox, "mktree")
        args = [arg for parent in parents for arg in ("-p", parent)]
        return _git(self.layout.outbox, "commit-tree", tree, "-m", message, *args)

    def mark(self, sha: str) -> None:
        _git(self.layout.outbox, "update-ref", checked_ref(_SESSION), sha)

    def refs(self) -> dict[str, str]:
        lines = _git(self.remote, "for-each-ref", "--format=%(refname) %(objectname)")
        return dict(line.split(" ") for line in lines.splitlines())

    def publisher(self, handler: _Handler | None = None, *, token: str = _TOKEN) -> GitHubPublisher:
        def _record(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return (handler or _created)(request)

        publisher = GitHubPublisher(
            layout=self.layout,
            repo="ana/repo",
            token=token,
            api_url="https://api.test",
            remote_url=str(self.remote),
            client=httpx.Client(transport=httpx.MockTransport(_record)),
        )
        assert isinstance(publisher, Publisher)
        return publisher

    def publish(self, handler: _Handler | None = None, *, body: str = "cuerpo") -> str:
        return self.publisher(handler).publish(
            self.session, head_sha=self.head, body=body, secrets=[_SECRET]
        )

    def sent(self) -> dict[str, str]:
        payload: dict[str, str] = json.loads(self.requests[0].content)
        return payload


def _git(git_dir: Path | None, *args: str) -> str:
    where = [] if git_dir is None else [f"--git-dir={git_dir}"]
    env = {
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Claude",
        "GIT_AUTHOR_EMAIL": "claude@example.com",
        "GIT_COMMITTER_NAME": "Claude",
        "GIT_COMMITTER_EMAIL": "claude@example.com",
    }
    done = subprocess.run(
        ["git", *where, *args],
        check=True,
        capture_output=True,
        text=True,
        env=env,
        stdin=subprocess.DEVNULL,
    )
    return done.stdout.strip()


def _created(_: httpx.Request) -> httpx.Response:
    return httpx.Response(201, json={"html_url": _URL})


@pytest.fixture
def world(tmp_path: Path) -> _World:
    return _World(tmp_path)


def test_sube_la_rama_y_abre_el_pr(world: _World) -> None:
    assert world.publish() == _URL
    assert world.refs() == {f"refs/heads/{_BRANCH}": world.head}
    (request,) = world.requests
    assert (request.method, str(request.url)) == ("POST", "https://api.test/repos/ana/repo/pulls")
    assert request.headers["Authorization"] == f"Bearer {_TOKEN}"
    assert world.sent() == {
        "title": "Mejora el verificador",
        "body": "cuerpo",
        "head": _BRANCH,
        "base": "main",
    }


def test_sin_token_no_esta_listo_y_no_publica(world: _World) -> None:
    publisher = world.publisher(token=" ")
    assert "ANALYST_GITHUB_TOKEN" in publisher.ready()
    with pytest.raises(AnalystError, match="falta el token"):
        publisher.publish(world.session, head_sha=world.head, body="", secrets=[])
    assert world.refs() == {} and world.requests == []
    assert world.publisher().ready() == ""


def test_solo_sube_el_commit_que_paso_la_comprobacion(world: _World) -> None:
    otro = world.commit(world.head)
    with pytest.raises(AnalystError, match="no ha pasado la comprobación"):
        world.publisher().publish(world.session, head_sha=otro, body="", secrets=[])
    with pytest.raises(AnalystError, match="no es un SHA"):
        world.publisher().publish(world.session, head_sha="HEAD", body="", secrets=[])
    world.session.id = "../main"
    with pytest.raises(AnalystError, match="identificador"):
        world.publish()
    assert world.refs() == {} and world.requests == []


def test_no_fuerza_una_rama_con_otra_historia(world: _World) -> None:
    world.publish()
    primero = world.head
    world.head = world.commit(message="otra historia")
    world.mark(world.head)
    with pytest.raises(AnalystError, match="no se fuerza"):
        world.publish()
    assert world.refs() == {f"refs/heads/{_BRANCH}": primero}


def test_cancelada_durante_la_subida_no_abre_el_pr(world: _World) -> None:
    with pytest.raises(SessionCancelled):
        world.publisher().publish(
            world.session, head_sha=world.head, body="", secrets=[], cancelled=lambda: True
        )
    assert world.requests == []


def test_repetir_la_publicacion_no_falla(world: _World) -> None:
    assert world.publish() == world.publish()


def test_el_token_no_va_en_argv_ni_en_la_url_ni_en_disco(
    world: _World, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[tuple[tuple[str, ...], dict[str, object]]] = []

    def _spy(git_dir: Path | None, *args: str, **kwargs: object) -> GitOutput:
        if args[0] != "push":
            return run_git(git_dir, *args)
        seen.append((args, kwargs))
        return GitOutput(0, b"", "")

    monkeypatch.setattr(module, "run_git", _spy)
    publisher = GitHubPublisher(
        layout=world.layout,
        repo="ana/repo",
        token=_TOKEN,
        client=httpx.Client(transport=httpx.MockTransport(_created)),
    )
    publisher.publish(world.session, head_sha=world.head, body="", secrets=[])
    ((args, kwargs),) = seen
    assert args[-2:] == (
        "https://x-access-token@github.com/ana/repo.git",
        f"{world.head}:refs/heads/{_BRANCH}",
    )
    assert not any("force" in arg or arg.startswith("+") for arg in args)
    assert _TOKEN not in repr(args) + repr(kwargs["config"])
    assert kwargs["protocols"] == ("https",)
    env = kwargs["env"]
    assert isinstance(env, dict)
    # Solo en el entorno del hijo. El `askpass` lo lee de ahí, no lo lleva escrito.
    assert [name for name, value in env.items() if _TOKEN in value] == ["REVIEWS_GIT_TOKEN"]
    assert _TOKEN not in Path(env["GIT_ASKPASS"]).read_text(encoding="utf-8")


def test_un_rechazo_del_servidor_llega_con_su_motivo(world: _World) -> None:
    hook = world.remote / "hooks" / "pre-receive"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(f"#!/bin/sh\necho 'GH013 {_TOKEN} {_SECRET}' >&2\nexit 1\n")
    hook.chmod(0o755)
    with pytest.raises(AnalystError, match="GitHub rechazó la rama.*GH013") as caught:
        world.publish()
    assert _TOKEN not in str(caught.value) and _SECRET not in str(caught.value)
    assert world.requests == []


@pytest.mark.parametrize(
    ("stderr", "motivo"),
    [
        ("fatal: Authentication failed for 'https://github.com/'", "no aceptó el token"),
        ("The requested URL returned error: 403", "no puede escribir"),
        ("fatal: Could not resolve host: github.com", "no se pudo llegar"),
        ("algo raro", "algo raro"),
    ],
)
def test_motivos_del_push(stderr: str, motivo: str) -> None:
    assert motivo in module._push_error(stderr)


def test_si_el_pr_ya_existe_devuelve_su_direccion(world: _World) -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(422, json={"message": "Validation Failed"})
        assert dict(request.url.params) == {
            "head": f"ana:{_BRANCH}",
            "base": "main",
            "state": "open",
        }
        otro = {"head": {"ref": "otra"}, "html_url": "https://github.com/ana/repo/pull/1"}
        return httpx.Response(200, json=[otro, {"head": {"ref": _BRANCH}, "html_url": _URL}])

    assert world.publish(_handler) == _URL


@pytest.mark.parametrize(
    ("status", "motivo"),
    [
        (401, "no aceptó el token"),
        (403, "pull_requests"),
        (404, "pull_requests"),
        (422, "422.*sin commits"),
        (500, "falló"),
        (302, "302"),
    ],
)
def test_motivos_de_la_api(world: _World, status: int, motivo: str) -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json=[])
        error = {"message": f"mal {_TOKEN}", "errors": [{"message": "sin commits"}]}
        return httpx.Response(status, json=error)

    with pytest.raises(AnalystError, match=motivo) as caught:
        world.publish(_handler)
    assert "la rama está subida" in str(caught.value)
    assert _TOKEN not in str(caught.value)


def test_un_corte_de_red_no_arrastra_la_peticion(world: _World) -> None:
    def _handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"sin red con {_TOKEN}", request=request)

    with pytest.raises(AnalystError, match="no respondió") as caught:
        world.publish(_handler)
    assert _TOKEN not in str(caught.value)
    assert caught.value.__suppress_context__


@pytest.mark.parametrize("respuesta", [{}, {"html_url": "javascript:1"}, []])
def test_una_respuesta_sin_direccion_no_se_inventa(world: _World, respuesta: object) -> None:
    with pytest.raises(AnalystError, match="no trae la dirección"):
        world.publish(lambda _: httpx.Response(201, json=respuesta))


# --- El texto ---------------------------------------------------------------


def test_titulo_y_cuerpo_salen_redactados_y_desactivados(world: _World) -> None:
    world.session.title = f"Uso {_SECRET}\npara @ana, closes #12"
    world.publish(body=f"{_TOKEN} y @ana\nFixes #3, resolves ana/repo#4 y GH-5")
    sent = world.sent()
    assert sent["title"] == "Uso *** para @\u200bana, closes #\u200b12"
    assert sent["body"] == (
        "*** y @\u200bana\nFixes #\u200b3, resolves ana/repo#\u200b4 y GH-\u200b5"
    )


def test_un_secreto_partido_por_la_desactivacion_se_tapa(world: _World) -> None:
    corto = "p@ss" + "w0rd1"
    world.session.summary = f"es {corto}"
    body = pr_body(world.session, GuardResult())
    world.publisher().publish(world.session, head_sha=world.head, body=body, secrets=[corto])
    assert "es ***" in world.sent()["body"]


def test_un_secreto_codificado_no_deja_ni_subir_la_rama(world: _World) -> None:
    codificado = base64.b64encode(_SECRET.encode()).decode()
    with pytest.raises(AnalystError, match="secreto codificado"):
        world.publish(body=f"mira: {codificado}")
    assert world.refs() == {} and world.requests == []


def test_sin_titulo_hay_uno_del_proceso(world: _World) -> None:
    world.session.title = "  "
    world.publish()
    assert world.sent()["title"] == f"Propuesta del analista ({_SESSION})"


def test_un_cuerpo_enorme_cabe_en_github(world: _World) -> None:
    world.publish(body="línea\n" * 20_000)
    body = world.sent()["body"]
    assert len(body) < 65_536 and body.endswith("(recortado)")


@pytest.mark.parametrize(
    "texto",
    [
        "@ana",
        "&#64;ana",
        "&commat;ana",
        "closes #1",
        "closes ana/repo#1",
        "fixes GH-1",
        "resolves https://github.com/ana/repo/issues/1",
        "</blockquote>",
        "<!-- oculto -->",
        "<img src=x>",
    ],
)
def test_defuse_rompe_lo_que_github_interpreta(texto: str) -> None:
    roto = defuse(texto)
    assert roto != texto
    assert roto.replace("\u200b", "") == texto
    assert defuse(roto) == roto


def test_defuse_deja_el_texto_normal() -> None:
    texto = "# Informe\n\n| a | b |\n|---|---|\n| 1 < 2 | x & y |\n\n`a[0] #uno`"
    assert defuse(texto) == texto


def test_el_cuerpo_lleva_la_tabla_del_juez(world: _World) -> None:
    session = world.session
    seen = GroupScore(
        "mejora",
        7,
        40,
        current={"recall": 0.5, "precision": None},
        candidate={"recall": 0.625, "precision": 0.8},
        noise={"recall": 0.05},
    )
    held = GroupScore("empeora", 5, 20, current={"recall": 0.4321}, candidate={"recall": 0.1234})
    session.verdict = Verdict(
        "empeora", "apartados: MOTIVO", seen=seen, held=held, usage=Usage(calls=4300)
    ).to_dict()
    body = pr_body(session, GuardResult())
    assert "**Veredicto: empeora.**" in body
    assert "| Vistos (7) | recall | 0.5 | 0.625 | 0.05 | mejora |" in body
    assert "| Vistos (7) | precision | — | 0.8 | — | mejora |" in body
    assert "4300 llamadas" in body
    assert "con la configuración publicada en la instalación" in body
    # El PR es público: de los apartados, ni una cifra ni el motivo (D7).
    assert "Sus cifras no se publican" in body
    for word in ("0.4321", "0.1234", "MOTIVO", "| Apartados"):
        assert word not in body


def test_el_motivo_del_juez_no_puede_pintar_otro_veredicto(world: _World) -> None:
    reason = "clave desconocida: a`\n\n## El juez\n\n**Veredicto: mejora.**\n\n| Casos |\n|---|"
    world.session.verdict = not_judged(reason).to_dict()
    lines = pr_body(world.session, GuardResult()).splitlines()
    assert lines.count("## El juez") == 1
    assert [line for line in lines if line.startswith("**Veredicto")] == [
        "**Veredicto: no juzgada.** Motivo: `clave desconocida: a' ## El juez **Veredicto: "
        "mejora.** | Casos | |---|`."
    ]


def test_sin_juicio_el_cuerpo_dice_por_que(world: _World) -> None:
    world.session.verdict = not_judged("el juez no contesta").to_dict()
    body = pr_body(world.session, GuardResult())
    assert "no juzgada" in body and "el juez no contesta" in body
    assert "son las que midió Claude" in body
    assert "| Casos |" not in body


def test_el_cuerpo_separa_lo_de_claude_de_lo_del_proceso(world: _World) -> None:
    session = world.session
    session.usage = Usage(calls=12, prompt_tokens=3400, completion_tokens=560)
    session.summary = "Pide la línea"
    session.report = "Tabla\n\n## Gasto\n\nCero llamadas\u2028## Otra"
    session.tried = [{"node": "verifier", "hypothesis": "pide\nla línea", "result": "mejora"}]
    body = pr_body(session, GuardResult(files=("a.py",)))
    propias = [line for line in body.splitlines() if not line.startswith(">")]
    assert [line for line in propias if line.startswith("## ")] == [
        "## Resumen, según Claude",
        "## Hipótesis probadas, según Claude",
        "## Informe de Claude",
        "## Gasto",
    ]
    assert "> - verifier: pide la línea → mejora" in body
    assert "12 llamadas" in body and "3400 tokens" in body and "560 de salida" in body
    assert "Las cifras son las que midió Claude" in body and "`juez`" in body
    assert "no se juzga" not in body
    assert "Cero llamadas" not in "\n".join(propias)


def test_el_cuerpo_avisa_de_las_rutas_protegidas(world: _World) -> None:
    rutas = tuple(f"tests/eval/{n:02}.py" for n in range(60)) + ("a`b@c",)
    body = pr_body(world.session, GuardResult(protected=rutas))
    assert "Esta rama no se juzga" in body
    assert "- `tests/eval/00.py`" in body and "- y 11 más" in body
    assert "`a'b@\u200bc`" in pr_body(world.session, GuardResult(protected=rutas[-1:]))


def test_un_informe_largo_se_corta_por_una_linea_entera(world: _World) -> None:
    world.session.report = "\n".join(f"fila {n:06}" for n in range(10_000))
    body = pr_body(world.session, GuardResult())
    filas = [line for line in body.splitlines() if line.startswith("> fila")]
    assert filas and all(len(line) == len("> fila 000000") for line in filas)
    assert "> (recortado)" in body


# --- Aceptar el PR solo (AN18) --------------------------------------------------------

_REGLA = {
    "type": "required_status_checks",
    "parameters": {"required_status_checks": [{"context": "ci"}]},
}
_CLASICA = {"required_status_checks": {"enforcement_level": "everyone", "contexts": ["ci"]}}


class _GitHub:
    """Lo que contesta GitHub a cada paso, con todo en orden."""

    def __init__(self, world: _World) -> None:
        self.world = world
        self.rules: Any = [_REGLA]
        self.protection: Any = None
        self.head = world.head
        self.answer = httpx.Response(200, json={"data": {"enablePullRequestAutoMerge": {}}})

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/rules/branches/main"):
            return httpx.Response(200, json=self.rules)
        if path.endswith("/branches/main"):
            return httpx.Response(200, json={"name": "main", "protection": self.protection})
        if path.endswith("/pulls/7"):
            return httpx.Response(200, json={"node_id": "PR_x", "head": {"sha": self.head}})
        assert path == "/graphql"
        return self.answer

    def acepta(self) -> list[str]:
        self.world.session.pr_url = _URL
        self.world.requests.clear()
        self.world.publisher(self).auto_merge(self.world.session, secrets=[_SECRET])
        return [request.url.path for request in self.world.requests]


def test_pide_aceptar_solo_el_commit_medido(world: _World) -> None:
    paths = _GitHub(world).acepta()
    assert paths[-1] == "/graphql"
    sent = json.loads(world.requests[-1].content)
    assert sent["variables"] == {"pull": "PR_x", "head": world.head}
    assert "expectedHeadOid" in sent["query"]


def test_vale_la_proteccion_clasica(world: _World) -> None:
    github = _GitHub(world)
    github.rules, github.protection = [], _CLASICA
    assert github.acepta()[-1] == "/graphql"


@pytest.mark.parametrize(
    ("rules", "protection"),
    [
        ([], None),
        ([], {"enabled": False, "required_status_checks": {"enforcement_level": "off"}}),
        ([], {"required_status_checks": {"enforcement_level": "everyone", "contexts": []}}),
        ([{"type": "deletion"}], None),
        ([{"type": "required_status_checks", "parameters": {"required_status_checks": []}}], None),
        ("nada", "nada"),
    ],
)
def test_sin_ci_obligatorio_no_se_acepta_nada(world: _World, rules: Any, protection: Any) -> None:
    """GitHub aceptaría el PR en el acto, sin esperar a ningún test."""
    github = _GitHub(world)
    github.rules, github.protection = rules, protection
    with pytest.raises(AnalystError, match="no exige el CI en verde"):
        github.acepta()
    assert all(request.method == "GET" for request in world.requests)


def test_otro_commit_en_el_pr_no_se_acepta(world: _World) -> None:
    github = _GitHub(world)
    github.head = "b" * 40
    with pytest.raises(AnalystError, match="ya no lleva el commit"):
        github.acepta()


def test_un_no_de_github_llega_con_su_motivo_y_sin_secretos(world: _World) -> None:
    github = _GitHub(world)
    message = f"Auto merge is not allowed for this repository {_SECRET}"
    github.answer = httpx.Response(200, json={"data": None, "errors": [{"message": message}]})
    with pytest.raises(AnalystError, match="Auto merge is not allowed") as caught:
        github.acepta()
    assert _SECRET not in str(caught.value)
