"""Subproceso de Claude del analista (090 AN7). El CLI es un ejecutable falso."""

from __future__ import annotations

import base64
import json
import os
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from agent_review.analyst import claude as module
from agent_review.analyst.claude import (
    SubprocessClaudeWorker,
    analyst_argv,
    analyst_prompt,
    sweep_user,
)
from agent_review.analyst.layout import Layout
from agent_review.analyst.model import (
    AnalystError,
    AnalystSession,
    Outcome,
    SessionCancelled,
    SessionRequest,
)
from agent_review.analyst.ports import ClaudeWorker, GatewayGrant, Prepared
from agent_review.claude_session import write_session

# Por partes: ningún escáner los toma por reales.
_TOKEN = "sk-" + "ant-" + "oat01-" + "Zq7" * 12
_KEY = "gw-" + "sesion-" + "b4K9" * 6
_GRANT = GatewayGrant(base_url="http://pasarela:4100/v1", key=_KEY)

_OK = {
    "mejora": True,
    "titulo": "Verificador más estricto",
    "resumen": "Sube el recall",
    "probado": [{"nodo": "verifier", "hipotesis": "pide la línea", "resultado": "mejora"}],
}


class _Bench:
    """Un clon, una entrega y un `claude` falso cuyo cuerpo escribe cada test."""

    def __init__(self, tmp_path: Path) -> None:
        self.root = tmp_path
        self.layout = Layout(tmp_path / "analista")
        self.session = AnalystSession(
            id="an-0123abcd", request=SessionRequest(max_calls=40, timeout_s=20.0)
        )
        self.prepared = Prepared(
            clone=self.layout.clone,
            inputs=self.layout.inputs(self.session.id),
            delivery=self.layout.delivery(self.session.id),
            branch="analista/an-0123abcd",
            base_sha="a" * 40,
        )
        for folder in (self.prepared.clone, self.prepared.inputs, self.prepared.delivery):
            folder.mkdir(parents=True)
        self.session_path = tmp_path / "session.json"
        write_session(self.session_path, _TOKEN, ttl_s=0)
        self.events: list[dict[str, Any]] = []

    def limit(self, **changes: Any) -> None:
        raw = {**self.session.request.to_dict(), **changes}
        self.session.request = SessionRequest.from_dict(raw)

    def run(self, body: str, *, cancelled: Callable[[], bool] = lambda: False) -> Outcome:
        script = self.root / "claude"
        script.write_text(f"#!{sys.executable}\n{_PRELUDE}\n{body}\n", encoding="utf-8")
        script.chmod(0o755)
        worker = SubprocessClaudeWorker(
            layout=self.layout,
            session_path=self.session_path,
            argv_prefix=(str(script),),
            poll_s=0.05,
            grace_s=0.2,
        )
        assert isinstance(worker, ClaudeWorker)
        return worker.run(
            self.session,
            self.prepared,
            _GRANT,
            on_event=self.events.append,
            cancelled=cancelled,
        )


_PRELUDE = """\
import json, os, signal, subprocess, sys, time
def say(**event):
    print(json.dumps(event), flush=True)
def deliver(result, report="# Informe"):
    folder = os.environ["ANALISTA_ENTREGA"]
    with open(os.path.join(folder, "resultado.json"), "w") as handle:
        handle.write(result if isinstance(result, str) else json.dumps(result))
    if report is not None:
        with open(os.path.join(folder, "informe.md"), "w") as handle:
            handle.write(report)
def done(text="listo"):
    say(type="result", subtype="success", is_error=False, result=text)
"""


@pytest.fixture
def bench(tmp_path: Path) -> _Bench:
    return _Bench(tmp_path)


def _alive(pid: int) -> bool:
    """Vivo y no zombi: el huérfano lo recoge el init, cuando toque."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8")
    except (FileNotFoundError, ProcessLookupError):
        return False
    return stat.rsplit(")", 1)[1].split()[0] != "Z"


def _dies(pid: int) -> bool:
    limit = time.monotonic() + 2
    while time.monotonic() < limit:
        if not _alive(pid):
            return True
        time.sleep(0.02)
    return False


def test_una_sesion_entera_devuelve_el_resultado(bench: _Bench) -> None:
    outcome = bench.run(f"deliver({_OK!r})\ndone()")
    assert outcome == Outcome(
        improved=True,
        title="Verificador más estricto",
        summary="Sube el recall",
        report="# Informe",
        tried=({"node": "verifier", "hypothesis": "pide la línea", "result": "mejora"},),
    )


def test_el_entorno_no_lleva_los_secretos_del_proceso(
    bench: _Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    secretos = {
        "LLM_API_KEY": "clave-" + "del-proveedor",
        "ANALYST_GITHUB_TOKEN": "gh" + "p_" + "x" * 30,
        "GITHUB_TOKEN": "gh" + "p_" + "y" * 30,
        "DATABASE_URL": "postgresql://u:c@postgres/reviews",
        "REDIS_URL": "redis://redis:6379/0",
        "ANALYST_GATEWAY_TOKEN_FILE": "/var/pasarela/token",
        "LANGSMITH_API_KEY": "lsv2" + "_pt_abc",
        "UN_SECRETO_NUEVO": "nadie-lo-ha-nombrado",
    }
    for name, value in secretos.items():
        monkeypatch.setenv(name, value)
    volcado = bench.root / "entorno.json"
    bench.run(f"json.dump(dict(os.environ), open({str(volcado)!r}, 'w'))\ndeliver({_OK!r})\ndone()")
    env = json.loads(volcado.read_text(encoding="utf-8"))
    # Las pone el intérprete del ejecutable falso, no el entorno que se le da.
    env.pop("LC_CTYPE", None)
    assert set(env) == {
        "PATH",
        "HOME",
        "TMPDIR",
        "LANG",
        "CLAUDE_CODE_OAUTH_TOKEN",
        "CLAUDE_CONFIG_DIR",
        "DISABLE_UPDATES",
        "LLM_GATEWAY_URL",
        "LLM_API_KEY",
        "ANALISTA_ENTRADA",
        "ANALISTA_ENTREGA",
    }
    assert not set(env.values()) & set(secretos.values())
    assert env["LLM_API_KEY"] == _KEY
    assert env["LLM_GATEWAY_URL"] == _GRANT.base_url
    assert env["CLAUDE_CODE_OAUTH_TOKEN"] == _TOKEN
    assert env["ANALISTA_ENTREGA"] == str(bench.prepared.delivery)


def test_argv_con_todas_las_herramientas_y_las_reglas_del_repo() -> None:
    argv = analyst_argv(["claude"], model="opus", prompt="hola")
    assert argv[:2] == ["claude", "-p"]
    assert argv[argv.index("--permission-mode") + 1] == "bypassPermissions"
    # Sin `project` no se cargaría `.claude/settings.json`, con sus `deny`.
    assert argv[argv.index("--setting-sources") + 1] == "project"
    assert argv[argv.index("--output-format") + 1] == "stream-json"
    assert argv[argv.index("--model") + 1] == "opus"
    assert "--verbose" in argv
    assert not {"--allowedTools", "--disallowedTools", "--bare"} & set(argv)
    assert argv[-1] == "hola"
    assert "--model" not in analyst_argv(["claude"], model="", prompt="hola")


def test_el_prompt_da_la_skill_por_ruta_los_topes_y_las_carpetas(bench: _Bench) -> None:
    bench.limit(node="verifier", timeout_s=5400)
    text = analyst_prompt(bench.session, bench.prepared)
    skill = text.index(".agents/skills/afinar-grafo/SKILL.md")
    assert skill < text.index(".agents/skills/afinar-grafo/servicio.md")
    assert "`verifier`" in text
    assert "40 llamadas" in text and "90 minutos" in text
    assert str(bench.prepared.inputs) in text and "ANALISTA_ENTRADA" in text
    assert str(bench.prepared.delivery) in text and "ANALISTA_ENTREGA" in text
    assert "resultado.json" in text and "informe.md" in text
    bench.limit(node="")
    assert "Elige tú el nodo" in analyst_prompt(bench.session, bench.prepared)


def test_los_pasos_son_legibles_y_van_redactados(bench: _Bench) -> None:
    codificado = base64.b64encode(_TOKEN.encode()).decode()
    clon = bench.prepared.clone
    bench.run(
        f"""
say(type="system", subtype="init", model="opus")
say(type="assistant", message={{"content": [
    {{"type": "thinking", "thinking": "esto no se enseña"}},
    {{"type": "text", "text": "La sesión es {_TOKEN}"}},
    {{"type": "tool_use", "name": "Bash", "input": {{"command": "echo {_KEY}\\nls"}}}},
    {{"type": "tool_use", "name": "Write",
      "input": {{"file_path": "{clon}/src/a.py", "content": "contenido largo"}}}},
    {{"type": "text", "text": "{codificado}"}},
]}})
say(type="user", message={{"content": [{{"type": "tool_result", "content": "salida"}}]}})
print("esto no es json", flush=True)
print("[1]", flush=True)
deliver({_OK!r})
done("fin")
"""
    )
    assert [(e["kind"], e["text"]) for e in bench.events] == [
        ("inicio", "Claude Code con opus"),
        ("texto", "La sesión es ***"),
        ("herramienta", "Bash: echo *** ls"),
        ("herramienta", "Write: src/a.py"),
        ("texto", "(oculto: llevaba una credencial codificada)"),
        ("resultado", "fin"),
    ]
    assert all(set(e) == {"at", "kind", "text"} for e in bench.events)
    assert all(isinstance(e["at"], float) for e in bench.events)


def test_un_paso_largo_se_recorta_despues_de_tapar(bench: _Bench) -> None:
    relleno = "a " * 95
    bench.run(
        f"""
say(type="assistant", message={{"content": [
    {{"type": "tool_use", "name": "Bash", "input": {{"command": "{relleno}{_TOKEN}"}}}}]}})
deliver({_OK!r})
done()
"""
    )
    texto = bench.events[0]["text"]
    assert len(texto) <= 201
    assert "sk-" not in texto


def test_un_fallo_al_guardar_un_paso_no_para_la_sesion(bench: _Bench) -> None:
    class _Roto(list[dict[str, Any]]):
        def append(self, item: dict[str, Any]) -> None:
            raise RuntimeError("sin redis")

    bench.events = _Roto()
    assert bench.run(f"deliver({_OK!r})\ndone()").improved


_DEJA_HIJO = """
hijo = subprocess.Popen([sys.executable, "-c",
    "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(60)"])
open({pid!r}, "w").write(str(hijo.pid))
"""


def test_el_tope_de_tiempo_mata_al_grupo_entero(bench: _Bench) -> None:
    pid = bench.root / "pid"
    bench.limit(timeout_s=0.6)
    start = time.monotonic()
    with pytest.raises(AnalystError, match="tope de tiempo"):
        bench.run(
            "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
            + _DEJA_HIJO.format(pid=str(pid))
            + "time.sleep(60)"
        )
    assert time.monotonic() - start < 5
    assert _dies(int(pid.read_text()))


def test_cancelar_corta_aunque_el_cli_este_callado(bench: _Bench) -> None:
    pid = bench.root / "pid"
    start = time.monotonic()
    with pytest.raises(SessionCancelled):
        bench.run(
            _DEJA_HIJO.format(pid=str(pid)) + "time.sleep(60)",
            cancelled=lambda: pid.exists() and bool(pid.read_text()),
        )
    assert time.monotonic() - start < 5
    assert _dies(int(pid.read_text()))


def test_no_poder_preguntar_no_es_cancelar(bench: _Bench) -> None:
    def _sin_redis() -> bool:
        raise ConnectionError("sin redis")

    assert bench.run(f"deliver({_OK!r})\ndone()", cancelled=_sin_redis).improved


def test_al_terminar_bien_tampoco_queda_nadie(bench: _Bench) -> None:
    """El hijo hereda la salida: esperar a que se cierre dejaría la sesión colgada."""
    pid = bench.root / "pid"
    start = time.monotonic()
    bench.run(_DEJA_HIJO.format(pid=str(pid)) + f"deliver({_OK!r})\ndone()")
    assert time.monotonic() - start < 5
    assert _dies(int(pid.read_text()))


def test_mucha_salida_no_bloquea_ni_pierde_el_final(bench: _Bench) -> None:
    bench.run(
        f"""
for n in range(1000):
    say(type="user", message={{"content": "x" * 1000}})
sys.stderr.write("y" * 200000)
deliver({_OK!r})
done("el final")
"""
    )
    assert bench.events[-1]["text"] == "el final"


def test_una_linea_enorme_se_descarta(bench: _Bench, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(module, "_LINE_LIMIT", 1000)
    enorme = 'say(type="assistant", message={"content": [{"type": "text", "text": "z" * 5000}]})'
    bench.run(f"{enorme}\ndeliver({_OK!r})\ndone()")
    assert [e["kind"] for e in bench.events] == ["resultado"]


def test_sin_root_no_se_barre_ningun_usuario(monkeypatch: pytest.MonkeyPatch) -> None:
    """`kill(-1)` sin bajar de usuario se llevaría por delante al que lo lanza."""
    monkeypatch.setattr(module, "demote", lambda _user: None)

    def _nunca(*_: object, **__: object) -> None:
        raise AssertionError("no debería lanzar nada")

    monkeypatch.setattr(module.subprocess, "run", _nunca)
    sweep_user()


@pytest.mark.parametrize(
    ("cuerpo", "motivo"),
    [
        (
            'say(type="result", subtype="success", is_error=True, api_error_status=429,'
            ' result="algo")\nsys.exit(1)',
            "cupo de Claude agotado",
        ),
        (
            'say(type="result", subtype="success", is_error=True,'
            ' result="You\'ve hit your limit · resets 3pm")\nsys.exit(1)',
            "cupo de Claude agotado",
        ),
        (
            'say(type="rate_limit_event", rate_limit_info={"status": "rejected"})\nsys.exit(1)',
            "cupo de Claude agotado",
        ),
        (
            'say(type="result", subtype="success", is_error=True,'
            ' result="Invalid API key · Please run /login")\nsys.exit(1)',
            "sesión de Claude no vale",
        ),
        ('sys.stderr.write("se rompió algo\\n")\nsys.exit(3)', "código 3.*se rompió algo"),
        (
            'say(type="result", subtype="error_during_execution", is_error=False)',
            "acabó con un error",
        ),
    ],
)
def test_cada_final_malo_tiene_su_motivo(bench: _Bench, cuerpo: str, motivo: str) -> None:
    # Aunque haya una entrega válida: el CLI no llegó a terminar.
    with pytest.raises(AnalystError, match=motivo):
        bench.run(f"deliver({_OK!r})\n{cuerpo}")


def test_un_error_no_lleva_la_sesion_dentro(bench: _Bench) -> None:
    with pytest.raises(AnalystError) as caught:
        bench.run(f'sys.stderr.write("token {_TOKEN} rechazado")\nsys.exit(1)')
    assert _TOKEN not in str(caught.value)
    assert "***" in str(caught.value)


def test_sin_sesion_de_claude_no_se_lanza_nada(bench: _Bench) -> None:
    bench.session_path.unlink()
    marca = bench.root / "lanzado"
    with pytest.raises(AnalystError, match="no hay sesión de Claude"):
        bench.run(f"open({str(marca)!r}, 'w')")
    assert not marca.exists()


def test_sin_ejecutable_hay_motivo(bench: _Bench) -> None:
    worker = SubprocessClaudeWorker(
        layout=bench.layout,
        session_path=bench.session_path,
        argv_prefix=(str(bench.root / "no-existe"),),
    )
    with pytest.raises(AnalystError, match="no se pudo lanzar"):
        worker.run(
            bench.session,
            bench.prepared,
            _GRANT,
            on_event=bench.events.append,
            cancelled=lambda: False,
        )


@pytest.mark.parametrize(
    "cambio", [{"model": "--dangerously"}, {"node": "x`; rm"}, {"timeout_s": 0.0}]
)
def test_una_peticion_rara_no_llega_al_argv(bench: _Bench, cambio: dict[str, Any]) -> None:
    bench.limit(**cambio)
    with pytest.raises(AnalystError):
        bench.run("done()")
    assert bench.events == []


def test_sin_mejora_no_hace_falta_informe(bench: _Bench) -> None:
    outcome = bench.run('deliver({"mejora": False}, report=None)\ndone()')
    assert outcome == Outcome(improved=False)


@pytest.mark.parametrize(
    ("entrega", "motivo"),
    [
        ("pass", "sin dejar resultado.json"),
        ('deliver("{")', "no es JSON"),
        ('deliver("[" * 100000)', "no es JSON"),
        ("deliver([])", "no es un objeto"),
        ('deliver({"mejora": "sí"})', "`mejora`"),
        ('deliver({"mejora": True, "resumen": "r"})', "falta `titulo`"),
        ('deliver({"mejora": False, "titulo": 3})', "`titulo` tiene que ser un texto"),
        ('deliver({"mejora": False, "titulo": "t" * 201})', "`titulo` pasa de 200"),
        ('deliver({"mejora": False, "probado": {}})', "`probado`"),
        ('deliver({"mejora": False, "probado": [{}] * 51})', "`probado`"),
        ('deliver({"mejora": False, "probado": ["x"]})', "`probado`"),
        ('deliver({"mejora": False, "probado": [{"nodo": "v"}]})', "falta `hipotesis`"),
        (f"deliver({_OK!r}, report=None)", "no deja informe.md"),
        (f"deliver({_OK!r}, report='i' * 200001)", "pasa de 200000 bytes"),
    ],
)
def test_una_entrega_invalida_dice_que_le_falta(bench: _Bench, entrega: str, motivo: str) -> None:
    with pytest.raises(AnalystError, match=motivo):
        bench.run(f"{entrega}\ndone()")


def test_un_enlace_en_la_entrega_no_se_sigue(bench: _Bench) -> None:
    ajeno = bench.root / "ajeno"
    ajeno.write_text("de root", encoding="utf-8")
    with pytest.raises(AnalystError, match="no es un fichero corriente"):
        bench.run(
            f"deliver({_OK!r}, report=None)\n"
            f"os.symlink({str(ajeno)!r}, os.environ['ANALISTA_ENTREGA'] + '/informe.md')\ndone()"
        )


def test_la_entrega_sale_redactada_y_se_puede_guardar(bench: _Bench) -> None:
    raro = {**_OK, "titulo": f"Uso\n{_TOKEN}", "resumen": "nulo \x00 y suelto \ud800"}
    outcome = bench.run(f"deliver({raro!r}, report='la clave es {_KEY}')\ndone()")
    assert outcome.title == "Uso ***"
    assert outcome.report == "la clave es ***"
    assert "\x00" not in outcome.summary
    outcome.summary.encode("utf-8")


def test_el_home_solo_conserva_las_caches(bench: _Bench) -> None:
    """Lo que una sesión deje en el HOME no da órdenes a la siguiente."""
    home = bench.layout.claude_home
    for name in (
        ".bashrc",
        ".profile",
        ".claude/settings.json",
        ".claude/CLAUDE.md",
        ".local/lib/python3.12/site-packages/usercustomize.py",
        ".config/uv/uv.toml",
        ".npm/_npx/x/index.js",
        ".cache/otra/y",
        ".npm/_cacache/z",
        ".cache/uv/w",
        "cerrado/dentro",
    ):
        (home / name).parent.mkdir(parents=True, exist_ok=True)
        (home / name).write_text("de otra sesión", encoding="utf-8")
    (home / "cerrado").chmod(0)
    (home / "enlace").symlink_to(bench.prepared.inputs)
    (bench.prepared.inputs / "medida.json").write_text("{}", encoding="utf-8")
    vistos = bench.root / "vistos"
    bench.run(
        "home = os.environ['HOME']\n"
        "found = [os.path.relpath(os.path.join(d, f), home)"
        " for d, _, fs in os.walk(home) for f in fs]\n"
        f"open({str(vistos)!r}, 'w').write(json.dumps([sorted(found), sorted(os.listdir(home))]))\n"
        f"deliver({_OK!r})\ndone()"
    )
    assert json.loads(vistos.read_text(encoding="utf-8")) == [
        [".cache/uv/w", ".npm/_cacache/z"],
        [".cache", ".claude", ".npm", "tmp"],
    ]
    assert (bench.prepared.inputs / "medida.json").exists()


def test_una_entrega_cerrada_se_lee_igual(bench: _Bench) -> None:
    outcome = bench.run(
        f"deliver({_OK!r})\nfolder = os.environ['ANALISTA_ENTREGA']\n"
        "os.chmod(folder + '/informe.md', 0)\nos.chmod(folder, 0)\ndone()"
    )
    assert outcome.report == "# Informe"


def test_se_barre_antes_de_empezar_y_al_terminar(
    bench: _Bench, monkeypatch: pytest.MonkeyPatch
) -> None:
    pasos: list[int] = []
    monkeypatch.setattr(module, "sweep_user", lambda: pasos.append(len(bench.events)))
    bench.run(f"deliver({_OK!r})\ndone()")
    assert len(pasos) == 2 and pasos[0] == 0


def test_corre_en_el_clon_y_en_su_propio_grupo(bench: _Bench) -> None:
    donde = bench.root / "donde"
    bench.run(
        f"open({str(donde)!r}, 'w').write(os.getcwd() + ' ' + str(os.getpgid(0) == os.getpid()))\n"
        f"deliver({_OK!r})\ndone()"
    )
    assert donde.read_text() == f"{os.path.realpath(bench.prepared.clone)} True"
