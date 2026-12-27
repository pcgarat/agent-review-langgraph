#!/usr/bin/env python3
"""CLI del harness de evaluacion de la review.

Tres modos, mapeados a los comandos `make`:

- `report` (`make eval`): si el caso tiene grabacion, *replay* sin red. Si no,
  imprime el oraculo (tamanos y etiquetas) y no inventa una medida.
- `record` (`make eval RECORD=1`): corre contra el modelo real y escribe
  `recorded.json`. Es el unico camino que produce grabaciones versionadas.
- `live` (`make eval LIVE=1`): corre contra el modelo real sin grabar.

`maestro` (`make eval-maestro`, 088 D8) no mide: compara una review `claude`
y una `llm` del mismo PR y commit, leídas del historial, y da sus pistas.

`apartar` (`make eval-apartar`, 088 D11) no mide: guarda en Postgres un caso
apartado desde un directorio de fuera del repo. Solo dice nombre, versión y
tamaño, nunca lo que el caso contiene.

`apartados` (`make eval-apartados`, 088 AF30) mide los casos apartados en
*replay* y escribe solo cifras agregadas y el veredicto.

`barrido` (`make eval-barrido`, 088 AF17) mide en *replay* sobre
`recorded_completa.json` las variantes de roster, verificador, política, cupo
e inline. Sin red.

`examen` (`make eval-examen`, 088 AF20) pone un nodo en vivo, reproduce el
resto desde `recorded_completa.json` y repite *k* pasadas de fábrica y
candidata. Gasta modelo.

Dos configuraciones (088): `grafo`, por defecto, es el grafo de producción con
los diales de fábrica y graba en `recorded_grafo.json`; `correctness` es la
medida de siempre, con `--tools` y `--verifier` y sus ficheros de antes.

Sin `--case` recorre `tests/eval/gold`. Este script solo traduce argumentos a un
`EvalRequest`: la medida la corre `agent_review.eval_jobs.run_eval`, la misma
funcion que usa el `eval-worker` del escritorio (083).
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from agent_review.eval_jobs import (  # noqa: E402
    CONFIG_CORRECTNESS,
    CONFIG_GRAFO,
    CONFIGS,
    ROLE,
    SINKS,
    EvalRefused,
    EvalRequest,
    load_modules,
    measure_errors,
    promote,
    run_eval,
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluacion de la review (006)")
    parser.add_argument(
        "mode",
        nargs="?",
        default="report",
        choices=(
            "report",
            "record",
            "live",
            "banco",
            "buscar",
            "promover",
            "maestro",
            "apartar",
            "apartados",
            "barrido",
            "examen",
        ),
        help=(
            "report (replay), record (regraba), live (modelo real), banco, buscar, "
            "promover (escribe una grabación candidata en su caso), maestro (pistas "
            "de una review claude frente a una llm del mismo commit), apartar (guarda "
            "un caso apartado en Postgres), apartados (mide los apartados; solo agregados), "
            "barrido (replay sobre la grabación completa; sin red) "
            "o examen (un nodo en vivo, el resto en replay; gasta modelo)"
        ),
    )
    parser.add_argument(
        "--candidata",
        default=None,
        help=(
            "id de la grabación candidata que promueve `promover` (gr-...), "
            "o nombre/ruta del YAML de configuración que mide `examen`"
        ),
    )
    parser.add_argument(
        "--raiz",
        default=None,
        help="directorio de casos donde escribe `promover`; por defecto, el del gold set",
    )
    parser.add_argument(
        "--case",
        default=None,
        help="directorio de un caso; por defecto, todos los de tests/eval/gold",
    )
    parser.add_argument(
        "--compare",
        default=None,
        help="ruta del baseline (expected_report.json) para el delta",
    )
    parser.add_argument(
        "--config",
        choices=CONFIGS,
        default=None,
        help=(
            f"{CONFIG_GRAFO} (por defecto) mide el grafo de producción; "
            f"{CONFIG_CORRECTNESS} la medida de un revisor. --tools o --verifier "
            f"implican {CONFIG_CORRECTNESS}"
        ),
    )
    parser.add_argument(
        "--sink",
        choices=SINKS,
        default="file",
        help=(
            "adónde va una grabación: file (por defecto) escribe el fichero del caso; "
            "candidate la deja como candidata en Postgres (`make eval-completa`, "
            "configuración completa: la grabación completa del 088)"
        ),
    )
    parser.add_argument(
        "--recording",
        default="",
        help=(
            "fichero de grabacion del caso. Por defecto, el de la configuración: "
            "recorded_grafo.json, o recorded.json y recorded_tools.json con herramientas "
            "(014 RH11)"
        ),
    )
    parser.add_argument(
        "--tools",
        action="store_true",
        help=(
            f"el rol `{ROLE}` revisa con herramientas de lectura, como el dial "
            "`review_tools_roles` del worker (014 RH11)"
        ),
    )
    parser.add_argument(
        "--strict",
        action="store_true",
        help="la guardia sale 1 si una compuerta falla (P0, trampa, lote o medida inválida)",
    )
    parser.add_argument(
        "--verifier",
        choices=("off", "on"),
        default="off",
        help=(
            "corre el nodo `verify` (009) con el rol `verifier`: es el escenario de "
            "produccion, donde un REFUTED sale DROP. Off (por defecto) mide la "
            "precision cruda del revisor, el baseline de 008"
        ),
    )
    parser.add_argument("--repo", default="", help="`maestro`: repositorio del PR (owner/nombre)")
    parser.add_argument("--pr", type=int, default=None, help="`maestro`: número del PR")
    parser.add_argument(
        "--commit",
        default="",
        help="`maestro`: SHA o prefijo; por defecto, el último con review de los dos motores",
    )
    parser.add_argument(
        "--claude", default="", help="`maestro`: review_key de la review claude del historial"
    )
    parser.add_argument(
        "--llm", default="", help="`maestro`: review_key de la review llm del historial"
    )
    parser.add_argument("--json", action="store_true", help="`maestro`: salida en JSON")
    parser.add_argument(
        "--nodo",
        default="",
        help="`examen`: persona, orchestrator, verifier o seams",
    )
    parser.add_argument(
        "--k",
        type=int,
        default=3,
        help="`examen`: pasadas de fábrica y de candidata (3)",
    )
    parser.add_argument(
        "--caso",
        default="",
        help="`apartar`: directorio del caso, fuera del repo (make eval-apartar CASO=<dir>)",
    )
    args = parser.parse_args(argv)
    if args.compare and args.case is None:
        raise SystemExit("--compare pide --case: cada caso compara contra su propio baseline")
    if args.mode == "buscar":
        _harness, banco = load_modules()
        return int(banco.buscar())
    if args.mode == "promover":
        return _promover(args.candidata, Path(args.raiz) if args.raiz else None)
    if args.mode == "maestro":
        return _maestro(args)
    if args.mode == "apartar":
        return _apartar(args.caso)
    if args.mode == "apartados":
        return _apartados()
    if args.mode == "barrido":
        return _barrido(args.case)
    if args.mode == "examen":
        return _examen(args.nodo, args.candidata, args.case, args.k)
    verifier = args.verifier == "on"
    config = args.config or (CONFIG_CORRECTNESS if args.tools or verifier else CONFIG_GRAFO)
    try:
        request = EvalRequest(
            mode=args.mode,
            cases=(args.case,) if args.case else (),
            tools=args.tools,
            verifier=verifier,
            strict=args.strict,
            recording=args.recording,
            compare=args.compare,
            config=config,
            sink=args.sink,
        )
        return run_eval(request).code
    except EvalRefused as exc:
        raise SystemExit(str(exc)) from None


def _promover(candidate_id: str | None, root: Path | None = None) -> int:
    if not candidate_id:
        print("promover pide --candidata <id> (make eval-promover CANDIDATA=<id>)", file=sys.stderr)
        return 2
    try:
        target = promote(candidate_id, root=root)
    except EvalRefused as exc:
        print(f"no se promueve: {exc}", file=sys.stderr)
        return 2
    # En el contenedor de `make eval-promover` la ruta real es la del repo.
    shown = f"tests/eval/gold/{target.parent.name}/{target.name}"
    print(f"Escrita la candidata {candidate_id} en {shown}. Revisa `git diff` y haz el commit.")
    return 0


def _maestro(args: argparse.Namespace) -> int:
    """Pistas del motor claude frente al llm (088 D8). Solo lee: ni modelo ni VCS."""
    import json

    from agent_review.maestro import MaestroError, comparar, open_sources, render
    from agent_review.settings import Settings

    if not args.repo or args.pr is None:
        print("maestro pide --repo y --pr (make eval-maestro REPO=... PR=...)", file=sys.stderr)
        return 2
    try:
        settings = Settings()
        history, read_values = open_sources(settings.redis_url, settings.database_url)
        comparison = comparar(
            history,
            read_values,
            repo=args.repo,
            pr_id=args.pr,
            commit=args.commit,
            claude_key=args.claude,
            llm_key=args.llm,
        )
    except MaestroError as exc:
        print(f"maestro: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(comparison.to_dict(), ensure_ascii=False, indent=2))
    else:
        print(render(comparison))
    return 0


def _apartar(directory: str) -> int:
    """Guarda un caso apartado (088 D11). No escribe nada en el repo."""
    from agent_review.eval_heldout import HeldoutRefused, set_aside

    if not directory:
        print("apartar pide --caso <dir> (make eval-apartar CASO=<dir>)", file=sys.stderr)
        return 2
    try:
        content, version = set_aside(directory)
    except HeldoutRefused as exc:
        print(f"no se aparta: {exc}", file=sys.stderr)
        return 2
    print(
        f"Apartado {content.name} v{version}: {len(content.files)} ficheros, "
        f"{content.size} bytes. No se ha escrito nada en el repo."
    )
    return 0


def _barrido(case: str | None) -> int:
    """Barrido sin coste sobre la grabación completa (088 AF17)."""
    sys.path.insert(0, str(ROOT / "tests" / "eval"))
    import barrido  # type: ignore[import-not-found]

    argv = ["--case", case] if case else []
    return int(barrido.main(argv))


def _examen(nodo: str, candidata: str | None, case: str | None, k: int) -> int:
    """Examen de un nodo (088 AF20). Un nodo en vivo; el resto, replay."""
    sys.path.insert(0, str(ROOT / "tests" / "eval"))
    import examen  # type: ignore[import-not-found]

    if not nodo or not candidata:
        print(
            "examen pide --nodo y --candidata (make eval-examen NODO=... CANDIDATA=...)",
            file=sys.stderr,
        )
        return 2
    argv = ["--nodo", nodo, "--candidata", candidata, "--k", str(k)]
    if case:
        argv.extend(["--case", case])
    return int(examen.main(argv))


def _apartados() -> int:
    """Mide los apartados (088 AF30). Solo agregados y veredicto."""
    from agent_review.eval_heldout import HeldoutRefused, measure_heldout

    try:
        print(measure_heldout())
    except HeldoutRefused as exc:
        print(f"apartados: {exc}", file=sys.stderr)
        return 2
    except Exception:
        # Un traceback podría llevar el nombre o la ruta de un caso apartado.
        print("apartados: la medida no se pudo completar", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except measure_errors() as exc:
        # Un lote sin revisar, o un prompt que ya no casa, no es 0 recall (R2c, 068).
        print(f"medida invalida: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
