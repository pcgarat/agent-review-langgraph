#!/usr/bin/env python3
"""CLI del harness de evaluacion de la review.

Tres modos, mapeados a los comandos `make`:

- `report` (`make eval`): si el caso tiene grabacion, *replay* sin red. Si no,
  imprime el oraculo (tamanos y etiquetas) y no inventa una medida.
- `record` (`make eval RECORD=1`): corre contra el modelo real y escribe
  `recorded.json`. Es el unico camino que produce grabaciones.
- `live` (`make eval LIVE=1`): corre contra el modelo real sin grabar.

Sin `--case` recorre `tests/eval/gold`. El harness vive en `tests/eval/harness.py`
(sin `__init__.py`); este script anade esa carpeta a `sys.path`.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests" / "eval"))

import banco  # noqa: E402
import goldset  # noqa: E402  (depende del sys.path de arriba)
import harness  # noqa: E402

from agent_review.eval_runs import try_store  # noqa: E402
from agent_review.eval_score import Scored, remember, score_published  # noqa: E402
from agent_review.models_registry import ModelRegistry  # noqa: E402
from agent_review.node_prompts import role_body  # noqa: E402
from agent_review.policy.engine import PolicyEngine, load_policy  # noqa: E402
from agent_review.ports.context import ContextLimits  # noqa: E402
from agent_review.ports.llm import FingerprintMismatch  # noqa: E402
from agent_review.settings import Settings  # noqa: E402

ROLE = "correctness"


def _persona_guide() -> str:
    """Guía de fábrica de `correctness`, la misma que monta el worker sin dial."""
    return role_body(Settings().node_prompts, ROLE)["guide"]


def _tool_limits(settings: Settings) -> ContextLimits:
    return ContextLimits(
        max_turns=settings.review_tools_max_turns,
        max_calls=settings.review_tools_max_calls,
        max_bytes=settings.review_tools_max_bytes,
    )


def _reader_factory(case: harness.Case, settings: Settings) -> harness.ReviewerReaderFactory | None:
    """Fabrica del caso si el rol esta activado y hay fixtures (014 RH10/RH11).

    `--tools` activa el mismo opt-in que el dial `review_tools_roles` del worker
    (los diales no se leen del entorno, 039 D1); sin fixtures versionados o sin
    `--tools`, el caso corre por el camino de 008 (una llamada por lote), que es el
    default de la medida.
    """
    if ROLE not in settings.review_tools_roles_list:
        return None
    if case.fixtures is None:
        raise SystemExit(
            f"el caso no trae `fixtures/head`: no se puede medir {ROLE} con herramientas; "
            "versiona los ficheros del caso (Q4 de 014) o quita `--tools`"
        )
    return harness.fixture_reader_factory(case)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Evaluacion de la review (006)")
    parser.add_argument(
        "mode",
        nargs="?",
        default="report",
        choices=("report", "record", "live", "banco", "buscar"),
        help="report (replay), record (regraba), live (modelo real), banco o buscar",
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
        "--recording",
        default="recorded.json",
        help=(
            "fichero de grabacion del caso (por defecto recorded.json). La variante "
            "con herramientas graba aparte (recorded_tools.json) para no pisar el "
            "baseline de 008 (014 RH11)"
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
    # El dial de fábrica enciende las herramientas para todas las personas; la
    # medida sin `--tools` sigue siendo la de una llamada por lote (008).
    settings = Settings().model_copy(update={"review_tools_roles": ROLE if args.tools else ""})
    if args.mode == "buscar":
        return banco.buscar()
    if args.mode == "banco":
        return _banco(args)
    code = 0
    scored: list[Scored] = []
    sink = scored if args.mode == "report" else None
    for case_dir in _case_dirs(args.case):
        try:
            code = max(code, _run_one(args, case_dir, settings, sink))
        except (harness.IncompleteMeasurement, FingerprintMismatch) as exc:
            if args.mode != "report":
                raise
            print(f"medida invalida: {exc}", file=sys.stderr)
            scored.append(Scored(harness.load_case(case_dir).name, "fabrica", invalid=str(exc)))
            _persist(
                settings,
                command="eval",
                config=_config_dict(banco.factory_config()),
                scored=scored,
            )
            return 2
    if args.mode == "report":
        _persist(
            settings,
            command="eval",
            config=_config_dict(banco.factory_config()),
            scored=scored,
        )
    return code


def _banco(args: argparse.Namespace) -> int:
    """Fábrica y `auto` sobre los casos. No lee `recorded.json` para `auto`."""
    code = 0
    configs = (banco.factory_config(), banco.auto_config())
    scored: list[Scored] = []
    for config in configs:
        print(banco.format_config(config))
    for case_dir in _case_dirs(args.case):
        case = harness.load_case(case_dir)
        cells = banco.judge(tuple(banco.measure_cell(case, case_dir, config) for config in configs))
        for config, cell in zip(configs, cells, strict=True):
            print(banco.format_cell(cell))
            scored.append(_scored_cell(case, cell, tools=config.tools))
            if cell.invalid:
                hits = (banco.GateHit("invalida", cell.invalid),)
            elif cell.report is not None:
                hits = banco.gate_hits(case, cell.report)
            else:
                hits = ()
            for hit in hits:
                print(f"compuerta {hit.code}: {hit.detail}", file=sys.stderr)
            if hits:
                code = 1
    _persist(
        Settings(),
        command="banco",
        config={
            "name": "banco",
            "guide_sha256": configs[0].guide_sha256,
            "configs": [_config_dict(item) for item in configs],
        },
        scored=scored,
    )
    return code


def _case_dirs(raw: str | None) -> list[Path]:
    if raw:
        return [Path(raw)]
    found = goldset.discover()
    if not found:
        raise SystemExit(f"no hay casos en {goldset.GOLD_DIR}")
    return found


def _run_one(
    args: argparse.Namespace,
    case_dir: Path,
    settings: Settings,
    sink: list[Scored] | None = None,
) -> int:
    case = harness.load_case(case_dir)
    reader_factory = _reader_factory(case, settings)
    tool_limits = _tool_limits(settings) if reader_factory is not None else None
    recording_path = case_dir / args.recording
    use_verifier = args.verifier == "on"

    if args.mode == "record":
        return _record(
            case,
            recording_path,
            reader_factory=reader_factory,
            tool_limits=tool_limits,
            verifier=use_verifier,
        )
    if args.mode == "live":
        return _report(
            case,
            llm=harness.UsageMeter(_live_llm(recording=None)),
            mode="live",
            compare=args.compare,
            reader_factory=reader_factory,
            tool_limits=tool_limits,
            verifier=use_verifier,
            strict=args.strict,
        )
    if not recording_path.exists():
        if args.compare:
            print(f"{case.name}: no hay grabación que comparar", file=sys.stderr)
            return 2
        _print_oracle(case)
        if sink is not None:
            sink.append(Scored(case.name, "fabrica", invalid="sin grabación recorded.json"))
        return 0
    recording = harness.Recording.load(recording_path)
    llm = harness.ReplayLlm(recording, case, role=ROLE)
    verifier = harness.fixture_verifier(case, harness.ReplayLlm(recording, case, role="verifier"))
    return _report(
        case,
        llm=llm,
        mode="replay",
        strict=args.strict,
        compare=args.compare,
        recording=recording,
        reader_factory=reader_factory,
        tool_limits=tool_limits,
        verifier=verifier if use_verifier else None,
        sink=sink,
    )


def _print_oracle(case: harness.Case) -> None:
    """El caso sin grabación no tiene recall: se enseña el oráculo y nada más."""
    print(
        f"{case.name}  size={case.size}  sin grabación: no hay medida  "
        f"expected={len(case.expected)}  must_not_report={len(case.must_not_report)}  "
        f"acceptable={len(case.acceptable)}"
    )
    for label in case.expected:
        print(f"  esperado  {label.difficulty:<6}  {label.severity}  {label.id}")
    for label in case.must_not_report:
        print(f"  trampa    {label.difficulty:<6}  {label.id}")


def _record(
    case: harness.Case,
    recording_path: Path,
    *,
    reader_factory: harness.ReviewerReaderFactory | None,
    tool_limits: ContextLimits | None,
    verifier: bool = False,
) -> int:
    recording = harness.Recording(
        case=case.name,
        case_fingerprint=harness.case_fingerprint(case),
        calls={},
    )
    # Sin tracker, la grabacion solo sabria el orden global; el tracker etiqueta
    # lote y turno de cada llamada (023 E0e).
    tracker = harness.BatchTracker()
    report, _run = _evaluate(
        case,
        llm=_ProgressLlm(_live_llm(recording=recording, tracker=tracker), role=ROLE),
        mode="live",
        recording=recording,
        reader_factory=reader_factory,
        tool_limits=tool_limits,
        verifier=(
            harness.fixture_verifier(
                case, _ProgressLlm(_live_llm(recording=recording, role="verifier"), role="verifier")
            )
            if verifier
            else None
        ),
    )
    recording_path.write_text(recording.dump(), encoding="utf-8")
    print(
        f"Grabadas {len(recording.calls)} llamada(s) en {recording_path} "
        f"· {len(report.matched) + len(report.unmatched)} hallazgo(s) publicado(s)"
    )
    return 0


def _report(
    case: harness.Case,
    *,
    llm,
    mode: str,
    compare: str | None,
    recording: harness.Recording | None = None,
    reader_factory: harness.ReviewerReaderFactory | None = None,
    tool_limits: ContextLimits | None = None,
    verifier=None,
    strict: bool = False,
    sink: list[Scored] | None = None,
) -> int:
    report, run = _evaluate(
        case,
        llm=llm,
        mode=mode,
        recording=recording,
        reader_factory=reader_factory,
        tool_limits=tool_limits,
        verifier=verifier,
    )
    if sink is not None:
        scored = score_published(
            case,
            run.published,
            skipped={
                path: str(getattr(reason, "value", reason)) for path, reason in run.skipped.items()
            },
            tools=reader_factory is not None,
            groups=run.groups,
            mode=mode,
            config_name="fabrica",
        )
        sink.append(scored)
    print(harness.to_json(report), end="")
    hits = banco.gate_hits(case, report)
    for hit in hits:
        print(f"compuerta {hit.code}: {hit.detail}", file=sys.stderr)
    if compare:
        baseline = _load_report(Path(compare))
        print(f"\nVeredicto frente a {compare}: {harness.compare(report, baseline).value}")
    if strict and hits:
        return 1
    return 0


def _evaluate(
    case: harness.Case,
    *,
    llm,
    mode: str,
    recording: harness.Recording | None = None,
    reader_factory: harness.ReviewerReaderFactory | None = None,
    tool_limits: ContextLimits | None = None,
    verifier=None,
):
    return harness.evaluate_detail(
        case,
        llm=llm,
        policy=_case_policy(case),
        mode=mode,
        recording=recording,
        reader_factory=reader_factory,
        tool_limits=tool_limits,
        verifier=verifier,
        guide=_persona_guide(),
        diff_strategy=_case_diff_strategy(case),
        batch_max_chars=_case_batch_chars(case),
        budget_total=_case_budget(case),
    )


def _case_diff_strategy(case: harness.Case) -> str:
    """`scope.diff_strategy` del caso manda sobre la fábrica (070 C2).

    Un caso que necesita partirse en lotes lo declara en su `labels.yaml`; el
    resto sigue con el camino de la fábrica. Un valor que no es una estrategia
    conocida se rechaza aquí: dentro del grafo caería a `entero` en silencio y el
    caso mediría un camino que no declara.
    """
    value = case.scope.get("diff_strategy")
    if value is None:
        return banco.factory_config().diff_strategy
    if not isinstance(value, str) or value not in ("entero", "auto"):
        raise SystemExit(
            f"el caso {case.name} declara diff_strategy={value!r}; vale 'entero' o 'auto'"
        )
    return value


def _case_batch_chars(case: harness.Case) -> int:
    """`scope.batch_max_chars` del caso manda sobre la fábrica (070 C2).

    Un tope bajo parte el diff en varios lotes sin inflar el caso: lo que se mide
    es la forma del PR grande, no el tamaño del fichero.
    """
    value = case.scope.get("batch_max_chars")
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return banco.factory_config().batch_max_chars


def _case_budget(case: harness.Case) -> int:
    """`scope.budget_tokens_per_pr` del caso, o el de la fábrica (070 C2).

    Hace falta en cuanto el caso se parte en grupos: sin presupuesto no se lanza
    ningún par y la corrida sale vacía sin decirlo.
    """
    value = case.scope.get("budget_tokens_per_pr")
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return Settings().llm_budget_tokens_per_pr


def _case_policy(case: harness.Case) -> PolicyEngine:
    """Politica del caso: la versionada. Desde 012 el `scope` no recorta por numero."""
    return load_policy(Settings().autonomy_policy)


def _live_llm(*, recording: harness.Recording | None, role: str = ROLE, tracker=None):
    settings = Settings()
    # `llm_reviewer_enabled` es un dial (040 D9): el eval no lo mira.
    registry = ModelRegistry.from_settings(settings, gated=False)
    port = registry.port_for(role)
    if port is None:
        raise SystemExit(
            f"El rol {role!r} no tiene modelo en el registro (models_registry): publica "
            "el modelo del rol, o pasa credenciales para `make eval RECORD=1`."
        )
    if recording is None:
        return port
    return harness.RecordingLlm(port, recording, role=role, tracker=tracker)


class _ProgressLlm:
    """Envuelve el puerto de grabacion y deja una linea por llamada en stderr.

    Una regrabacion tarda minutos sin ninguna senal intermedia; esto dice por
    donde va (llamadas y tokens) sin tocar la grabacion ni el informe.
    """

    def __init__(self, inner, *, role: str) -> None:
        self._inner = inner
        self._role = role
        self._calls = 0

    def __getattr__(self, name: str):
        return getattr(self._inner, name)

    def complete(self, **kwargs):
        reply = self._inner.complete(**kwargs)
        self._calls += 1
        print(
            f"  [{self._calls}] {self._role}: {reply.total_tokens} tokens "
            f"(finish={reply.finish_reason or '?'})",
            file=sys.stderr,
            flush=True,
        )
        return reply


def _config_dict(config: banco.EvalConfig) -> dict[str, object]:
    return {
        "name": config.name,
        "diff_strategy": config.diff_strategy,
        "batch_max_chars": config.batch_max_chars,
        "tools": config.tools,
        "verifier": config.verifier,
        "roster": list(config.roster),
        "model_id": config.model_id,
        "guide_sha256": config.guide_sha256,
    }


def _persist(
    settings: Settings,
    *,
    command: str,
    config: dict[str, object],
    scored: list[Scored],
) -> None:
    if not scored:
        return
    store = try_store(settings.database_url, timeout=1)
    if store is None:
        print("la corrida no se guardó: la base no responde", file=sys.stderr)
        return
    try:
        run_id = remember(
            store,
            mode="replay",
            origin="cli",
            command=command,
            config=config,
            guide_hash=str(config.get("guide_sha256") or ""),
            scored=scored,
        )
    except Exception as exc:
        print(f"la corrida no se guardó: {exc}", file=sys.stderr)
        return
    print(f"corrida {run_id}", file=sys.stderr)


def _scored_cell(case: harness.Case, cell: banco.Cell, *, tools: bool) -> Scored:
    if cell.report is None:
        return Scored(
            cell.case,
            cell.config,
            invalid=cell.invalid or "sin grabación",
            groups=cell.groups,
            path=cell.path,
            verdict=cell.verdict,
        )
    scored = score_published(
        case,
        cell.published,
        skipped=cell.skipped,
        tools=tools,
        groups=cell.groups,
        path=cell.path,
        config_name=cell.config,
    )
    hits = banco.gate_hits(case, cell.report)
    return Scored(
        case_name=case.name,
        config_name=cell.config,
        report=asdict(cell.report),
        gates=tuple({"code": hit.code, "detail": hit.detail} for hit in hits),
        verdict=cell.verdict,
        groups=cell.groups,
        path=cell.path,
        attribution=scored.attribution,
    )


def _load_report(path: Path) -> harness.Report:
    data = json.loads(path.read_text(encoding="utf-8"))
    return harness.Report(
        case=data["case"],
        mode=data["mode"],
        fingerprints=data.get("fingerprints", {}),
        counts=data.get("counts", {}),
        metrics=data.get("metrics", {}),
        usage=data.get("usage", {}),
        cache=data.get("cache", {}),
        cache_by_batch=data.get("cache_by_batch", {}),
        operations=data.get("operations", {}),
        skipped=data.get("skipped", {}),
        matched=tuple(data.get("matched", [])),
        unmatched=tuple(data.get("unmatched", [])),
        missing=tuple(data.get("missing", [])),
        acceptable=tuple(data.get("acceptable", [])),
        inverted=tuple(data.get("inverted", [])),
    )


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (harness.IncompleteMeasurement, FingerprintMismatch) as exc:
        # Un lote sin revisar, o un prompt que ya no casa, no es 0 recall (R2c, 068).
        print(f"medida invalida: {exc}", file=sys.stderr)
        raise SystemExit(2) from None
