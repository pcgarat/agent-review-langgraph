from __future__ import annotations

from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_MAKEFILE = _ROOT / "Makefile"


def test_ci_comprueba_el_escritorio_y_no_pasa_por_frontend() -> None:
    """El escritorio tumba `make ci` si falla. `frontend/` ya no entra."""
    text = _MAKEFILE.read_text(encoding="utf-8")
    line = next(line for line in text.splitlines() if line.startswith("ci:"))
    assert "frontend-ci" not in text
    assert "frontend-install" not in text
    assert "$(if $(ESCRITORIO_READY),escritorio-ci)" in line
    assert "ESCRITORIO_READY := $(wildcard $(ESCRITORIO)/package.json)" in text
    objetivo = text.split("escritorio-ci:", 1)[1].split("\n\n", 1)[0]
    assert "npm run build" in objetivo
    assert "test-fast" in line.split("##!")[0].split(":")[1].split()


def test_test_fast_no_entra_en_help_y_ci_no_corre_la_suite_dos_veces() -> None:
    """`help` son seis (037 D12); `test-fast` vive en `help-all` y `ci` lo usa."""
    text = _MAKEFILE.read_text(encoding="utf-8")
    fast = next(line for line in text.splitlines() if line.startswith("test-fast:"))
    assert "##!" not in fast, "`test-fast` no es una de las seis de `help`"
    assert "## " in fast, "pero sí tiene que salir en `help-all`"
    ci = next(line for line in text.splitlines() if line.startswith("ci:"))
    receta = ci.split(":", 1)[1]
    assert "test-fast" in receta and " test " not in receta, "la suite correría dos veces"


def test_el_workflow_de_github_comprueba_el_escritorio_y_no_el_frontend() -> None:
    """El CI instala Node y corre lo mismo que `make escritorio-ci`."""
    workflow = (_ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "frontend" not in workflow
    assert "setup-node" in workflow
    assert "npm ci --prefix escritorio" in workflow
    assert "npm run typecheck --prefix escritorio" in workflow
    assert "npm test --prefix escritorio" in workflow
    assert "npm run build --prefix escritorio" in workflow


def _make(*args: str) -> str:
    import subprocess

    return subprocess.run(
        ["make", "--no-print-directory", "UV=uv", *args],
        capture_output=True,
        text=True,
        check=True,
        cwd=Path(__file__).resolve().parents[1],
    ).stdout


def test_make_help_ensena_solo_las_seis_del_dia_a_dia() -> None:
    """037 D12: quien no conoce el proyecto ve seis órdenes, y `make up` primero.

    `test-fast` (2026-12-07) no entra aquí: el contrato son seis y `test` ya está.
    Vive en `help-all`, junto al resto de atajos.
    """
    import re

    ordenes = re.findall(r"^\s+(?:\x1b\[36m)?([a-z-]+)", _make("help"), re.MULTILINE)
    assert ordenes == ["up", "down", "status", "logs", "test", "ci"]


def test_las_ordenes_sustituidas_ya_no_existen() -> None:
    import re

    todas = re.sub(r"\x1b\[[0-9;]*m", "", _make("help-all"))
    ordenes = set(re.findall(r"^\s+([a-z][a-z-]*)\s", todas, re.MULTILINE))
    # Control: si el formato de `help-all` cambia, esto falla en vez de pasar vacío.
    assert {"up", "reset", "eval", "apparmor"} <= ordenes
    for vieja in (
        "panel",
        "claude",
        "panel-claude",
        "bootstrap",
        "eval-live",
        "eval-record",
        "eval-tools",
        "preparar",
    ):
        assert vieja not in ordenes, vieja


def test_down_incluye_el_perfil_stack_y_no_borra_volumenes() -> None:
    """Sin `--profile stack`, Compose deja en marcha api, worker y el gateway."""
    receta = _make("-n", "down")
    assert "--profile stack down --remove-orphans" in receta
    assert " -v" not in receta and "--volumes" not in receta


def test_eval_conserva_las_combinaciones_de_antes() -> None:
    """Las variantes de `eval-*` son variables de `make eval`; la de siempre es `correctness`."""
    casos = {
        (): "scripts/eval.py report",
        ("CONFIG=correctness",): "scripts/eval.py report --config correctness",
        ("TOOLS=1",): "uv run --extra dev python "
        "scripts/eval.py report --config correctness --tools --recording recorded_tools.json",
        ("VERIFIER=1",): "scripts/eval.py report --config correctness --tools "
        "--recording recorded_tools.json --verifier on",
        ("RECORD=1",): "scripts/eval.py record",
        ("RECORD=1", "VERIFIER=1"): "uv run --extra dev python "
        "scripts/eval.py record --config correctness --tools --recording recorded_tools.json "
        "--verifier on",
        ("LIVE=1",): "scripts/eval.py live",
        ("STRICT=1", "EVAL_COMPARE=/tmp/baseline.json"): "scripts/eval.py report "
        "--compare /tmp/baseline.json --strict",
    }
    for variables, esperado in casos.items():
        assert esperado in _make("-n", "eval", *variables), variables


def test_eval_en_vivo_con_herramientas_mide_correctness_y_no_el_grafo() -> None:
    """`LIVE=1 TOOLS=1` no puede caer al grafo entero: gastaría mucho más de lo pedido."""
    casos = {
        ("LIVE=1", "TOOLS=1"): "scripts/eval.py live --config correctness --tools",
        ("LIVE=1", "VERIFIER=1"): "scripts/eval.py live --config correctness --tools --verifier on",
    }
    for variables, esperado in casos.items():
        receta = _make("-n", "eval", *variables)
        assert esperado in receta, variables
        # En vivo no se lee ninguna grabación.
        assert "--recording" not in receta, variables


def test_eval_promover_corre_en_la_red_del_stack_y_escribe_en_el_repo() -> None:
    """Postgres no publica puerto: la promoción va en un contenedor de eval-worker."""
    receta = _make("-n", "eval-promover", "CANDIDATA=gr-1234abcd")
    assert "run --rm --no-deps -T --user" in receta
    assert '/tests/eval/gold:/promover/gold"' in receta
    assert "/src:/app/src:ro" in receta
    assert (
        'eval-worker python scripts/eval.py promover --candidata "gr-1234abcd" '
        "--raiz /promover/gold"
    ) in receta


def test_eval_maestro_corre_en_la_red_del_stack_y_solo_lee() -> None:
    """088 AF33: el historial y los hilos no publican puerto; no escribe en el repo."""
    receta = _make("-n", "eval-maestro", "REPO=acme/tienda", "PR=7", "COMMIT=abc", "JSON=1")
    assert "run --rm --no-deps -T" in receta
    assert "/src:/app/src:ro" in receta and "/scripts:/app/scripts:ro" in receta
    assert "/tests/eval/gold" not in receta
    assert (
        'eval-worker python scripts/eval.py maestro --repo "acme/tienda" --pr "7" '
        '--commit "abc" --json'
    ) in receta
    sin_commit = _make("-n", "eval-maestro", "REPO=acme/tienda", "PR=7")
    assert sin_commit.rstrip().endswith('maestro --repo "acme/tienda" --pr "7"')


def test_eval_completa_graba_una_candidata_en_la_red_del_stack() -> None:
    """088 AF13: la candidata vive en Postgres, así que graba desde un eval-worker."""
    receta = _make("-n", "eval-completa")
    assert "run --rm --no-deps -T --user" in receta
    assert "/src:/app/src:ro" in receta
    assert "/scripts:/app/scripts:ro" in receta
    assert receta.rstrip().endswith(
        "eval-worker python scripts/eval.py record --config completa --sink candidate"
    )
    uno = _make("-n", "eval-completa", "CASE=s-reembolso")
    assert uno.rstrip().endswith('--sink candidate --case "s-reembolso"')


def test_eval_examen_pide_nodo_y_candidata() -> None:
    """088 AF20: el examen gasta modelo y no pide el stack."""
    falta = _make_sin_check("eval-examen")
    assert falta.returncode == 2
    receta = _make("-n", "eval-examen", "NODO=verifier", "CANDIDATA=ejemplo")
    assert "scripts/eval.py examen" in receta
    assert "--nodo" in receta and "--candidata" in receta
    assert "eval-worker" not in receta


def test_eval_barrido_corre_en_replay_sin_contenedor() -> None:
    """088 AF17: el barrido no gasta modelo ni pide el stack."""
    receta = _make("-n", "eval-barrido")
    assert "scripts/eval.py barrido" in receta
    assert "eval-worker" not in receta
    uno = _make("-n", "eval-barrido", "CASE=s-reembolso")
    assert uno.rstrip().endswith('scripts/eval.py barrido --case "s-reembolso"')


def test_eval_completa_sale_en_la_ayuda_con_su_variable() -> None:
    import re

    todas = re.sub(r"\x1b\[[0-9;]*m", "", _make("help-all"))
    linea = next(line for line in todas.splitlines() if line.strip().startswith("eval-completa"))
    assert "CASE=" in linea


def _make_sin_check(*args: str):
    import subprocess

    return subprocess.run(
        ["make", "--no-print-directory", "UV=uv", *args],
        capture_output=True,
        text=True,
        check=False,
        cwd=_ROOT,
    )


def test_eval_apartar_monta_el_caso_en_solo_lectura_y_no_el_gold_set(tmp_path: Path) -> None:
    """088 AF29: el caso viene de fuera del repo y Postgres no publica puerto.

    `COMPOSE=echo` enseña la orden sin lanzar ningún contenedor.
    """
    caso = tmp_path / "x-apartado"
    caso.mkdir()
    hecho = _make_sin_check("eval-apartar", f"CASO={caso}", "COMPOSE=echo")
    assert hecho.returncode == 0, hecho.stdout + hecho.stderr
    receta = hecho.stdout
    assert "run --rm --no-deps -T --user" in receta
    assert f'-v "{caso.resolve()}:/apartar/x-apartado:ro"' in receta
    assert "/src:/app/src:ro" in receta and "/scripts:/app/scripts:ro" in receta
    assert "/tests/eval/gold" not in receta
    assert 'eval-worker python scripts/eval.py apartar --caso "/apartar/x-apartado"' in receta


def test_eval_apartar_rechaza_el_repo_y_lo_que_no_existe_sin_lanzar_nada(
    tmp_path: Path,
) -> None:
    """Sin `CASO`, con uno que no existe o con uno del repo, sale 2 antes del contenedor.

    Make sale 2 con cualquier receta que falle: lo que prueba que no se lanzó es que
    la orden del contenedor no sale en la salida (make la imprime antes de correrla),
    y con `COMPOSE=false` no lanzaría nada aunque llegara.
    """
    casos = {
        (): "pide CASO=",
        (f"CASO={tmp_path / 'nada'}",): "no existe el directorio",
        ("CASO=tests/eval/gold/s-reembolso",): "está dentro del repo",
        (f"CASO={_ROOT / 'docs'}",): "está dentro del repo",
    }
    for variables, motivo in casos.items():
        hecho = _make_sin_check("eval-apartar", *variables, "COMPOSE=false")
        assert hecho.returncode == 2, variables
        assert motivo in hecho.stdout, variables
        assert "run --rm" not in hecho.stdout, variables


def test_eval_apartados_mide_en_un_eval_worker_con_el_arbol_en_solo_lectura() -> None:
    receta = _make("-n", "eval-apartados")
    assert "run --rm --no-deps -T --user" in receta
    assert "/src:/app/src:ro" in receta and "/scripts:/app/scripts:ro" in receta
    assert "/tests/eval:/app/tests/eval:ro" in receta
    assert receta.rstrip().endswith("eval-worker python scripts/eval.py apartados")
