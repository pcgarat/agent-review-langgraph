#!/usr/bin/env python3
"""CLI del harness de evaluacion de la review.

Tres modos, mapeados a los comandos `make`:

- `report` (`make eval`): si el caso tiene grabacion, *replay* sin red. Si no,
  imprime el oraculo (tamanos y etiquetas) y no inventa una medida.
- `record` (`make eval RECORD=1`): corre contra el modelo real y escribe
  `recorded.json`. Es el unico camino que produce grabaciones versionadas.
- `live` (`make eval LIVE=1`): corre contra el modelo real sin grabar.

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
        choices=("report", "record", "live", "banco", "buscar", "promover"),
        help=(
            "report (replay), record (regraba), live (modelo real), banco, buscar o "
            "promover (escribe una grabación candidata en su caso)"
        ),
    )
    parser.add_argument(
        "--candidata",
        default=None,
        help="id de la grabación candidata que promueve `promover` (gr-...)",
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
    args = parser.parse_args(argv)
    if args.compare and args.case is None:
        raise SystemExit("--compare pide --case: cada caso compara contra su propio baseline")
    if args.mode == "buscar":
        _harness, banco = load_modules()
        return int(banco.buscar())
    if args.mode == "promover":
        return _promover(args.candidata, Path(args.raiz) if args.raiz else None)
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


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except measure_errors() as exc:
        # Un lote sin revisar, o un prompt que ya no casa, no es 0 recall (R2c, 068).
        print(f"medida invalida: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
