"""Una medida del gold set, pedida igual desde la consola y desde el escritorio (083).

`scripts/eval.py` traduce sus argumentos a un `EvalRequest`; el `eval-worker` lo
saca de su cola. Los dos llaman a `run_eval()`, que imprime lo mismo que la
consola de siempre y guarda la corrida en Postgres. El harness y el banco siguen
en `tests/eval` y se cargan como en `eval_score`: son código de medida, no del
grafo.
"""

from __future__ import annotations

import io
import json
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, TextIO

from agent_review.eval_recordings import Candidate, RecordingStore, try_recordings
from agent_review.eval_runs import VERSIONADA, EvalRunStore, try_store
from agent_review.eval_score import Scored, remember, score_published
from agent_review.goldset import goldset_root
from agent_review.models_config import REVIEW_ROLES
from agent_review.models_registry import ModelRegistry
from agent_review.node_prompts import role_body
from agent_review.policy.engine import PolicyEngine, load_policy
from agent_review.ports.context import ContextLimits
from agent_review.ports.llm import FingerprintMismatch
from agent_review.reviewer_prompts import PERSONA_ROLES
from agent_review.settings import Settings

ROLE = "correctness"
MODES = ("report", "record", "live", "banco")
SINKS = ("file", "candidate")

# Configuraciones de la medida (088 AF3). `grafo` es el grafo de producción con
# los diales de fábrica; `correctness`, la medida de siempre (un revisor, con
# `tools` y `verifier` como interruptores). `completa` (AF12) es la grabación
# completa: el grafo de producción con todas las personas que admite la puerta y
# el verificador sobre todos los candidatos. Cada una tiene su grabación.
CONFIG_GRAFO = "grafo"
CONFIG_CORRECTNESS = "correctness"
CONFIG_COMPLETA = "completa"
CONFIGS = (CONFIG_GRAFO, CONFIG_CORRECTNESS, CONFIG_COMPLETA)
# Las que corren el grafo de producción (`harness.run_graph_case`).
GRAPH_CONFIGS = (CONFIG_GRAFO, CONFIG_COMPLETA)
GRAPH_RECORDING = "recorded_grafo.json"
COMPLETA_RECORDING = "recorded_completa.json"


def default_recording(config: str, *, tools: bool = False) -> str:
    """Fichero de grabación de una configuración, si la petición no nombra otro."""
    if config == CONFIG_GRAFO:
        return GRAPH_RECORDING
    if config == CONFIG_COMPLETA:
        return COMPLETA_RECORDING
    return "recorded_tools.json" if tools else "recorded.json"


def config_of_recording(name: str) -> tuple[str, bool]:
    """Configuración y `tools` de una grabación por su fichero (088 AF39).

    Una candidata no dice su configuración: la da el fichero al que se promueve.
    """
    if name == GRAPH_RECORDING:
        return CONFIG_GRAFO, False
    if name == COMPLETA_RECORDING:
        return CONFIG_COMPLETA, False
    return CONFIG_CORRECTNESS, name == "recorded_tools.json"


def default_config(*, tools: bool, verifier: bool) -> str:
    """La configuración si la petición no la nombra: la de `make eval` (088 AF39).

    Pedir herramientas o verificador es pedir `correctness`, como en la consola.
    """
    return CONFIG_CORRECTNESS if tools or verifier else CONFIG_GRAFO


# Nodos que admite `make eval-examen NODO=` (088 AF20), en el orden del grafo. Viven
# aquí para que el escritorio ofrezca los mismos que el examen sabe medir (090 AN10).
EXAM_NODES = ("orchestrator", *PERSONA_ROLES, "verifier", "seams")

# Avance de un trabajo: `{"case", "index", "total", "state"}`. La consola no lo usa.
Progress = Callable[[Mapping[str, object]], None]


class EvalRefused(Exception):
    """La petición no se puede correr tal como viene. Reintentar no lo cambia."""


class EvalUnavailable(EvalRefused):
    """No se hizo porque la base no responde. Reintentarlo más tarde vale."""


@dataclass(frozen=True)
class EvalRequest:
    """Lo mismo que las variables de `make eval`, con nombre.

    `cases` vacío recorre todo el gold set. Cada entrada es un directorio o el
    nombre de un caso. `compare` es la ruta de un baseline en fichero: solo la
    consola la usa. `sink` dice dónde va una grabación: el fichero del caso
    (consola) o una candidata en Postgres (escritorio). `candidate` hace el
    *replay* con esa candidata en lugar de la grabación versionada.
    """

    mode: str = "report"
    cases: tuple[str, ...] = ()
    tools: bool = False
    verifier: bool = False
    strict: bool = False
    # Vacío: el de la configuración (`default_recording`).
    recording: str = ""
    compare: str | None = None
    sink: str = "file"
    origin: str = "cli"
    candidate: str = ""
    config: str = CONFIG_GRAFO

    def __post_init__(self) -> None:
        if self.mode not in MODES:
            raise EvalRefused(f"modo desconocido {self.mode!r}; vale {', '.join(MODES)}")
        if self.config not in CONFIGS:
            raise EvalRefused(
                f"configuración desconocida {self.config!r}; vale {', '.join(CONFIGS)}"
            )
        if self.config in GRAPH_CONFIGS and (self.tools or self.verifier):
            raise EvalRefused(
                "tools y verifier son de la configuración correctness: el grafo de "
                "producción ya monta herramientas y verificador según los diales"
            )
        if not self.recording:
            object.__setattr__(self, "recording", default_recording(self.config, tools=self.tools))
        if self.sink not in SINKS:
            raise EvalRefused(f"destino desconocido {self.sink!r}; vale {', '.join(SINKS)}")
        if self.compare and len(self.cases) != 1:
            raise EvalRefused("--compare pide --case: cada caso compara contra su propio baseline")
        if self.candidate and self.mode != "report":
            raise EvalRefused("una candidata solo sirve para un replay")

    def to_dict(self) -> dict[str, object]:
        body = asdict(self)
        body["cases"] = list(self.cases)
        return body

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> EvalRequest:
        known = {name: data[name] for name in cls.__dataclass_fields__ if name in data}
        if "cases" in known:
            known["cases"] = tuple(str(item) for item in known["cases"] or ())
        # Un trabajo encolado antes de la 088 no dice su configuración: era la única.
        known.setdefault("config", CONFIG_CORRECTNESS)
        return cls(**known)


@dataclass(frozen=True)
class EvalOutcome:
    """Código de salida de la consola y la corrida guardada, si se guardó."""

    code: int
    run_id: str | None = None


@dataclass
class _Ctx:
    request: EvalRequest
    harness: Any
    banco: Any
    out: TextIO
    err: TextIO
    store: EvalRunStore | None
    progress: Progress | None
    recordings: RecordingStore | None = None
    candidate: Candidate | None = None
    # Grabación ya cargada para medir un contenido que no vive en `candidate`.
    recording: Any = None
    created: list[str] = field(default_factory=list)
    run_id: str | None = None
    # Informes de la corrida, para la tabla por rol del final (088 AF8).
    reports: list[Any] = field(default_factory=list)

    def say(self, text: str = "", *, end: str = "\n") -> None:
        print(text, end=end, file=self.out)

    def warn(self, text: str) -> None:
        print(text, file=self.err, flush=True)

    def step(self, case: str, index: int, total: int, state: str) -> None:
        if self.progress is not None:
            self.progress({"case": case, "index": index, "total": total, "state": state})


def load_modules() -> tuple[Any, Any]:
    """`harness` y `banco` de `tests/eval`. Sin el gold set, un motivo claro."""
    from agent_review.eval_score import _modules

    try:
        return _modules()
    except ImportError as exc:
        raise EvalRefused(
            f"no se encuentra el harness del gold set junto a {goldset_root()}: "
            "la imagen o el montaje no traen tests/eval"
        ) from exc


def measure_errors() -> tuple[type[BaseException], ...]:
    """Lo que hace inválida una medida: un lote sin revisar o un prompt que no casa."""
    harness, _banco = load_modules()
    return (harness.IncompleteMeasurement, FingerprintMismatch)


def measure_recording(
    content: Mapping[str, Any] | str | bytes,
    recording_name: str,
    case_dir: Path,
) -> str | None:
    """Si una grabación se puede medir en `case_dir` (093 D1, D2).

    Reproduce el caso con la configuración que da el fichero (`config_of_recording`)
    y la salida descartada: no guarda corrida, no imprime y no llama al modelo. Una
    compuerta que salta (trampa, P0 perdido) no es un motivo de negativa: la medida
    se hizo. Devuelve `None` si se puede medir, o el motivo si no.
    """
    harness, banco = load_modules()
    try:
        if isinstance(content, str | bytes):
            data: Any = json.loads(content)
        else:
            data = content
        if not isinstance(data, Mapping):
            return "el contenido no es una grabación"
        recording = harness.Recording.from_dict(data)
    except Exception as exc:  # noqa: BLE001 - un contenido ilegible no se puede medir
        return f"la grabación no se puede leer: {exc}"
    config, tools = config_of_recording(recording_name)
    request = EvalRequest(
        mode="report",
        config=config,
        tools=tools,
        # El nombre del fichero no dice si se grabó con verificador: lo dicen sus llamadas.
        # En el grafo no se pide, porque ya lo lleva.
        verifier=config == CONFIG_CORRECTNESS
        and any(call.get("role") == "verifier" for call in recording.calls.values()),
        recording=recording_name,
    )
    ctx = _Ctx(
        request=request,
        harness=harness,
        banco=banco,
        out=io.StringIO(),
        err=io.StringIO(),
        store=None,
        progress=None,
        recording=recording,
    )
    try:
        settings = Settings().model_copy(
            update={"review_tools_roles": ROLE if request.tools else ""}
        )
        _run_one(ctx, case_dir, settings, sink=None)
    except EvalRefused as exc:
        return str(exc)
    except measure_errors() as exc:
        return str(exc)
    except Exception as exc:  # noqa: BLE001 - cualquier fallo al reproducir invalida la medida
        return f"no se pudo reproducir la grabación: {exc}"
    return None


def run_eval(
    request: EvalRequest,
    *,
    out: TextIO | None = None,
    err: TextIO | None = None,
    store: EvalRunStore | None = None,
    progress: Progress | None = None,
    recordings: RecordingStore | None = None,
) -> EvalOutcome:
    """Corre la petición. Imprime lo de la consola y guarda la corrida.

    `store` vacío abre Postgres con `DATABASE_URL`, como siempre hizo la
    consola. Un `record` o un `live` que no se puede medir levanta la
    excepción del harness: la consola sale 2, el trabajo va a la DLQ.
    """
    harness, banco = load_modules()
    ctx = _Ctx(
        request=request,
        harness=harness,
        banco=banco,
        out=out or sys.stdout,
        err=err or sys.stderr,
        store=store,
        progress=progress,
        recordings=recordings,
    )
    if request.mode == "banco":
        code = _banco(ctx)
        return EvalOutcome(code, ctx.run_id)
    # El dial de fábrica enciende las herramientas para todas las personas; la
    # medida sin `tools` sigue siendo la de una llamada por lote (008).
    settings = Settings().model_copy(update={"review_tools_roles": ROLE if request.tools else ""})
    dirs = _case_dirs(_prepare_recordings(ctx, settings))
    if request.config == CONFIG_GRAFO and request.mode in ("record", "live"):
        # Un grafo entero gasta mucho más que un revisor: se dice antes (088 D14).
        cost = estimate(replace(request, cases=tuple(str(item) for item in dirs)))
        ctx.warn(
            f"El grafo de producción hará al menos {cost['calls']} llamada(s) al modelo "
            f"en {cost['cases']} caso(s), más las del verificador "
            f"en hasta {cost['verifier_calls_max']} sitios del código"
        )
    if request.config == CONFIG_COMPLETA and request.mode in ("record", "live"):
        # La grabación completa es la más cara: sin tope en el verificador (088 AF13).
        cost = estimate(replace(request, cases=tuple(str(item) for item in dirs)))
        ctx.warn(
            f"La grabación completa hará al menos {cost['calls']} llamada(s) al modelo "
            f"en {cost['cases']} caso(s) ({cost['personas']} persona(s) en total), más una "
            "del verificador por cada hallazgo candidato, sin tope"
        )
    code = 0
    scored: list[Scored] = []
    # Un replay, una medida en vivo y una grabación dejan su corrida.
    sink: list[Scored] | None = scored
    for index, case_dir in enumerate(dirs):
        ctx.step(case_dir.name, index, len(dirs), "empieza")
        try:
            code = max(code, _run_one(ctx, case_dir, settings, sink))
        except measure_errors() as exc:
            if request.mode != "report":
                raise
            # Un Replay mide todos los casos: el inválido queda como celda y se
            # sigue con el siguiente (085 D3). La corrida se guarda una vez.
            ctx.warn(f"medida invalida: {exc}")
            scored.append(
                Scored(harness.load_case(case_dir).name, _cell_name(ctx), invalid=str(exc))
            )
            code = 2
        ctx.step(case_dir.name, index, len(dirs), "termina")
    if ctx.reports:
        # Recall, precision y trampas por rol, con su coste, sumando los casos (088 AF8).
        cases = len(ctx.reports)
        ctx.say(f"\nPor rol ({cases} caso{'' if cases == 1 else 's'}):")
        for line in harness.format_by_role(harness.aggregate_by_role(ctx.reports)):
            ctx.say(line)
    _persist(ctx, settings, command="eval", config=_request_config(ctx), scored=scored)
    if ctx.run_id and ctx.recordings is not None:
        for candidate_id in ctx.created:
            ctx.recordings.attach_run(candidate_id, ctx.run_id)
    return EvalOutcome(code, ctx.run_id)


def _prepare_recordings(ctx: _Ctx, settings: Settings) -> tuple[str, ...]:
    """Abre las candidatas si la petición las usa y fija los casos de un replay con una.

    Se comprueba antes de la primera llamada: una grabación que no tiene dónde
    guardarse no se paga.
    """
    request = ctx.request
    wants = bool(request.candidate) or (request.mode == "record" and request.sink == "candidate")
    if not wants:
        return request.cases
    if ctx.recordings is None:
        ctx.recordings = try_recordings(settings.database_url)
    if ctx.recordings is None:
        raise EvalRefused("las grabaciones candidatas viven en Postgres y la base no responde")
    if not request.candidate:
        return request.cases
    candidate = ctx.recordings.get(request.candidate)
    if candidate is None:
        raise EvalRefused(f"no existe la candidata {request.candidate}")
    if candidate.recording_name != request.recording:
        raise EvalRefused(
            f"la candidata {candidate.id} es una {candidate.recording_name}; "
            f"la medida pide {request.recording}"
        )
    if request.cases and [Path(item).name for item in request.cases] != [candidate.case_name]:
        raise EvalRefused(f"la candidata {candidate.id} es del caso {candidate.case_name}")
    ctx.candidate = candidate
    return (candidate.case_name,)


def _request_config(ctx: _Ctx) -> dict[str, object]:
    """El documento de la fábrica, con lo que la petición enciende.

    Un replay dice con qué grabación se hizo; una grabación, adónde fue.
    """
    if ctx.request.config in GRAPH_CONFIGS:
        body = graph_config(ctx.request.config)
    else:
        config = replace(
            ctx.banco.factory_config(),
            tools=ctx.request.tools,
            verifier=ctx.request.verifier,
        )
        body = _config_dict(config)
    if ctx.request.mode == "report":
        body["recording"] = f"candidata:{ctx.candidate.id}" if ctx.candidate else VERSIONADA
    elif ctx.request.mode == "record":
        body["recorded_to"] = "candidata" if ctx.request.sink == "candidate" else "fichero"
    return body


def _banco(ctx: _Ctx) -> int:
    """Fábrica y `auto` sobre los casos. No lee `recorded.json` para `auto`."""
    banco = ctx.banco
    harness = ctx.harness
    code = 0
    configs = (banco.factory_config(), banco.auto_config())
    scored: list[Scored] = []
    for config in configs:
        ctx.say(banco.format_config(config))
    dirs = _case_dirs(ctx.request.cases)
    for index, case_dir in enumerate(dirs):
        ctx.step(case_dir.name, index, len(dirs), "empieza")
        case = harness.load_case(case_dir)
        cells = banco.judge(tuple(banco.measure_cell(case, case_dir, config) for config in configs))
        for config, cell in zip(configs, cells, strict=True):
            ctx.say(banco.format_cell(cell))
            scored.append(_scored_cell(banco, case, cell, tools=config.tools))
            hits: tuple[Any, ...]
            if cell.invalid:
                hits = (banco.GateHit("invalida", cell.invalid),)
            elif cell.report is not None:
                hits = banco.gate_hits(case, cell.report)
            else:
                hits = ()
            for hit in hits:
                ctx.warn(f"compuerta {hit.code}: {hit.detail}")
            if hits:
                code = 1
        ctx.step(case_dir.name, index, len(dirs), "termina")
    _persist(
        ctx,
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


def case_dirs(cases: tuple[str, ...] = ()) -> list[Path]:
    """Directorios de los casos pedidos; todos si no se pide ninguno."""
    return _case_dirs(cases)


def _case_dirs(cases: tuple[str, ...]) -> list[Path]:
    root = goldset_root()
    if cases:
        found: list[Path] = []
        for raw in cases:
            path = Path(raw)
            if not path.is_dir() and (root / raw).is_dir():
                path = root / raw
            found.append(path)
        return found
    discovered = sorted(path.parent for path in root.glob("*/labels.yaml"))
    if not discovered:
        raise EvalRefused(f"no hay casos en {root}")
    return discovered


def _persona_guide() -> str:
    """Guía de fábrica de `correctness`, la misma que monta el worker sin dial."""
    return role_body(Settings().node_prompts, ROLE)["guide"]


def _tool_limits(settings: Settings) -> ContextLimits:
    return ContextLimits(
        max_turns=settings.review_tools_max_turns,
        max_calls=settings.review_tools_max_calls,
        max_bytes=settings.review_tools_max_bytes,
    )


def _reader_factory(ctx: _Ctx, case: Any, settings: Settings) -> Any:
    """Fabrica del caso si el rol esta activado y hay fixtures (014 RH10/RH11).

    `tools` activa el mismo opt-in que el dial `review_tools_roles` del worker
    (los diales no se leen del entorno, 039 D1); sin fixtures versionados o sin
    `tools`, el caso corre por el camino de 008 (una llamada por lote), que es el
    default de la medida.
    """
    if ROLE not in settings.review_tools_roles_list:
        return None
    if case.fixtures is None:
        raise EvalRefused(
            f"el caso no trae `fixtures/head`: no se puede medir {ROLE} con herramientas; "
            "versiona los ficheros del caso (Q4 de 014) o quita `--tools`"
        )
    return ctx.harness.fixture_reader_factory(case)


def _run_one(
    ctx: _Ctx,
    case_dir: Path,
    settings: Settings,
    sink: list[Scored] | None = None,
) -> int:
    if ctx.request.config in GRAPH_CONFIGS:
        return _run_graph(ctx, case_dir, sink)
    harness = ctx.harness
    request = ctx.request
    case = harness.load_case(case_dir)
    reader_factory = _reader_factory(ctx, case, settings)
    tool_limits = _tool_limits(settings) if reader_factory is not None else None
    recording_path = case_dir / request.recording

    if request.mode == "record":
        return _record(
            ctx,
            case,
            recording_path,
            reader_factory=reader_factory,
            tool_limits=tool_limits,
            sink=sink,
        )
    if request.mode == "live":
        return _report(
            ctx,
            case,
            llm=harness.UsageMeter(_live_llm(ctx, recording=None)),
            mode="live",
            reader_factory=reader_factory,
            tool_limits=tool_limits,
            verifier=(
                harness.fixture_verifier(case, _live_llm(ctx, recording=None, role="verifier"))
                if request.verifier
                else None
            ),
            sink=sink,
        )
    if ctx.candidate is not None:
        recording = harness.Recording.from_dict(ctx.candidate.content)
    elif ctx.recording is not None:
        recording = ctx.recording
    elif not recording_path.exists():
        if request.compare:
            ctx.warn(f"{case.name}: no hay grabación que comparar")
            return 2
        _print_oracle(ctx, case)
        if sink is not None:
            sink.append(Scored(case.name, "fabrica", invalid=f"sin grabación {request.recording}"))
        return 0
    else:
        recording = harness.Recording.load(recording_path)
    llm = harness.ReplayLlm(recording, case, role=ROLE)
    verifier = harness.fixture_verifier(case, harness.ReplayLlm(recording, case, role="verifier"))
    return _report(
        ctx,
        case,
        llm=llm,
        mode="replay",
        recording=recording,
        reader_factory=reader_factory,
        tool_limits=tool_limits,
        verifier=verifier if request.verifier else None,
        sink=sink,
    )


def _cell_name(ctx: _Ctx) -> str:
    """Nombre de la celda en la corrida: la fábrica de `correctness`, `grafo` o `completa`."""
    return ctx.request.config if ctx.request.config in GRAPH_CONFIGS else "fabrica"


def graph_settings(case: Any, base: Settings | None = None) -> Settings:
    """Diales de fábrica, o los de `base`, con lo que el caso declara en su `scope` (088 AF3).

    Lo que el caso no declara se queda como en producción. Una estrategia que no
    existe se rechaza aquí: dentro del grafo caería a `entero` en silencio.
    """
    scope = case.scope
    update: dict[str, object] = {}
    strategy = scope.get("diff_strategy")
    if strategy is not None:
        if not isinstance(strategy, str) or strategy not in ("entero", "auto"):
            raise EvalRefused(
                f"el caso {case.name} declara diff_strategy={strategy!r}; vale 'entero' o 'auto'"
            )
        update["llm_diff_strategy"] = strategy
    for key, dial in (
        ("batch_max_chars", "llm_batch_max_chars"),
        ("budget_tokens_per_pr", "llm_budget_tokens_per_pr"),
        ("review_max_findings", "llm_max_findings"),
    ):
        value = scope.get(key)
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            update[dial] = value
    settings = base if base is not None else Settings()
    return settings.model_copy(update=update) if update else settings


def graph_config(name: str = CONFIG_GRAFO) -> dict[str, object]:
    """El documento de la configuración `grafo`: lo que monta la fábrica (088 AF3).

    El hash cubre todas las guías y textos de `node_prompts`, no solo la de una
    persona: cambiar cualquiera cambia lo que se mide. `completa` (AF12) es la
    misma fábrica con el modo del harness: lo dice su nombre.
    """
    import hashlib

    settings = Settings()
    registry = ModelRegistry.from_settings(settings, gated=False)
    roster = [role for role in REVIEW_ROLES if registry.model_for(role)]
    prompts = json.dumps(settings.node_prompts, sort_keys=True, ensure_ascii=False)
    return {
        "name": name,
        "diff_strategy": settings.llm_diff_strategy,
        "batch_max_chars": settings.llm_batch_max_chars,
        "tools": bool(set(settings.review_tools_roles_list) & set(roster)),
        "verifier": bool(registry.model_for("verifier")),
        "orchestrator": bool(registry.model_for("orchestrator")),
        "seams": bool(registry.model_for("seams")),
        "grouper": bool(registry.model_for("grouper")),
        "roster": roster,
        "model_id": registry.model_for(ROLE) or "",
        "guide_sha256": "sha256:" + hashlib.sha256(prompts.encode("utf-8")).hexdigest(),
    }


def _run_graph(ctx: _Ctx, case_dir: Path, sink: list[Scored] | None) -> int:
    """Un caso con el grafo de producción: *replay*, en vivo o grabando (088 AF3).

    `grafo` y `completa` (AF12) corren igual; la segunda en el modo de la
    grabación completa del harness, con su propia grabación.
    """
    harness = ctx.harness
    request = ctx.request
    config = request.config
    case = harness.load_case(case_dir)
    settings = graph_settings(case)
    registry = ModelRegistry.from_settings(settings, gated=False)
    models = dict(registry.roles)
    recording_path = case_dir / request.recording

    def real(role: str) -> Any:
        port = registry.port_for(role)
        if port is None:
            raise EvalRefused(f"El rol {role!r} no tiene modelo en el registro (models_registry)")
        return port

    if request.mode == "record":
        recording = harness.Recording(
            case=case.name,
            case_fingerprint=harness.case_fingerprint(case),
            calls={},
            config=config,
        )

        def recorder(role: str) -> Any:
            inner = harness.RecordingLlm(
                real(role), recording, role=role, tracker=harness.BatchTracker()
            )
            return _ProgressLlm(inner, role=role, err=ctx.err)

        report, run = harness.evaluate_graph_detail(
            case,
            settings=settings,
            models=harness.CaseModels(models, recorder),
            mode="live",
            recording=recording,
            config=config,
        )
        _refuse_failed(ctx, case, run)
        if sink is not None:
            sink.append(_score(case, run, tools=run.tools, mode="live", config_name=config))
        where = _keep_recording(ctx, case, recording_path, recording)
        ctx.say(
            f"Grabadas {len(recording.order or ())} llamada(s) en {where} "
            f"· {report.counts['published']} hallazgo(s) publicado(s)"
        )
        return 0
    if request.mode == "live":
        report, run = harness.evaluate_graph_detail(
            case,
            settings=settings,
            models=harness.CaseModels(models, lambda role: harness.UsageMeter(real(role))),
            mode="live",
            config=config,
        )
        return _present(ctx, case, report, run, tools=run.tools, sink=sink)
    if ctx.candidate is not None:
        recording = harness.Recording.from_dict(ctx.candidate.content)
    elif ctx.recording is not None:
        recording = ctx.recording
    elif not recording_path.exists():
        if request.compare:
            ctx.warn(f"{case.name}: no hay grabación que comparar")
            return 2
        _print_oracle(ctx, case)
        if sink is not None:
            sink.append(Scored(case.name, config, invalid=f"sin grabación {request.recording}"))
        return 0
    else:
        recording = harness.Recording.load(recording_path)
    report, run = harness.evaluate_graph_detail(
        case,
        settings=settings,
        models=harness.CaseModels.replay(models, recording, case),
        mode="replay",
        recording=recording,
        config=config,
    )
    return _present(ctx, case, report, run, tools=run.tools, sink=sink)


def _print_oracle(ctx: _Ctx, case: Any) -> None:
    """El caso sin grabación no tiene recall: se enseña el oráculo y nada más."""
    ctx.say(
        f"{case.name}  size={case.size}  sin grabación: no hay medida  "
        f"expected={len(case.expected)}  must_not_report={len(case.must_not_report)}  "
        f"acceptable={len(case.acceptable)}"
    )
    for label in case.expected:
        ctx.say(f"  esperado  {label.difficulty:<6}  {label.severity}  {label.id}")
    for label in case.must_not_report:
        ctx.say(f"  trampa    {label.difficulty:<6}  {label.id}")


def _record(
    ctx: _Ctx,
    case: Any,
    recording_path: Path,
    *,
    reader_factory: Any,
    tool_limits: ContextLimits | None,
    sink: list[Scored] | None = None,
) -> int:
    harness = ctx.harness
    recording = harness.Recording(
        case=case.name,
        case_fingerprint=harness.case_fingerprint(case),
        calls={},
    )
    # Sin tracker, la grabacion solo sabria el orden global; el tracker etiqueta
    # lote y turno de cada llamada (023 E0e).
    tracker = harness.BatchTracker()
    report, run = _evaluate(
        ctx,
        case,
        llm=_ProgressLlm(
            _live_llm(ctx, recording=recording, tracker=tracker), role=ROLE, err=ctx.err
        ),
        mode="live",
        recording=recording,
        reader_factory=reader_factory,
        tool_limits=tool_limits,
        verifier=(
            harness.fixture_verifier(
                case,
                _ProgressLlm(
                    _live_llm(ctx, recording=recording, role="verifier"),
                    role="verifier",
                    err=ctx.err,
                ),
            )
            if ctx.request.verifier
            else None
        ),
    )
    _refuse_failed(ctx, case, run)
    if sink is not None:
        sink.append(_score(case, run, tools=reader_factory is not None, mode="live"))
    where = _keep_recording(ctx, case, recording_path, recording)
    ctx.say(
        f"Grabadas {len(recording.calls)} llamada(s) en {where} "
        f"· {report.counts['published']} hallazgo(s) publicado(s)"
    )
    return 0


def _refuse_failed(ctx: _Ctx, case: Any, run: Any) -> None:
    """Una grabación con lotes sin revisar no se guarda (R2c).

    Un lote `FAILED` (el proveedor rechazó la llamada, un error de parseo) no es
    una review que encontró menos: guardarla dejaría un fichero que el *replay*
    rechaza después. Se para antes de escribir y la consola sale 2.
    """
    if run.failed:
        paths = ", ".join(sorted(run.failed))
        raise ctx.harness.IncompleteMeasurement(
            f"{case.name}: la grabación dejó lotes sin revisar ({paths}) y no se guarda; "
            "mira el error del proveedor en la salida de error"
        )


def _keep_recording(ctx: _Ctx, case: Any, recording_path: Path, recording: Any) -> str:
    """El fichero del caso desde la consola; una candidata desde un trabajo (083 D4)."""
    if ctx.request.sink == "file":
        recording_path.write_text(recording.dump(), encoding="utf-8")
        return str(recording_path)
    assert ctx.recordings is not None  # lo abre `_prepare_recordings`
    models = _models(ctx)
    config = {**_request_config(ctx), "models": models}
    candidate_id = ctx.recordings.add(
        case_name=case.name,
        recording_name=recording_path.name,
        case_fingerprint=str(recording.case_fingerprint),
        config=config,
        model=models.get(ROLE, ""),
        content=json.loads(recording.dump()),
    )
    ctx.created.append(candidate_id)
    return f"la candidata {candidate_id} ({case.name}/{recording_path.name})"


def _models(ctx: _Ctx) -> dict[str, str]:
    """Modelo de cada rol que grabó. Las grabaciones versionadas no lo guardan."""
    registry = ModelRegistry.from_settings(Settings(), gated=False)
    if ctx.request.config in GRAPH_CONFIGS:
        return dict(sorted(registry.roles.items()))
    roles = (ROLE, "verifier") if ctx.request.verifier else (ROLE,)
    return {role: registry.model_for(role) or "" for role in roles}


def _score(case: Any, run: Any, *, tools: bool, mode: str, config_name: str = "fabrica") -> Scored:
    """La celda de una corrida. El grafo trae su roster y sus declinadas (088 AF3).

    En `correctness` la corrida no los trae (`None` y vacío): un solo revisor no
    tiene puerta ni orquestador.
    """
    return score_published(
        case,
        run.published,
        skipped={
            path: str(getattr(reason, "value", reason)) for path, reason in run.skipped.items()
        },
        tools=tools,
        declined=list(getattr(run, "declined", ()) or ()),
        roster=getattr(run, "roster", None),
        groups=run.groups,
        mode=mode,
        config_name=config_name,
        kept=getattr(run, "kept", None),
        shown=getattr(run, "shown", None),
        sources=getattr(run, "sources", None),
        usage_by_role=getattr(run, "usage_by_role", None),
    )


def _report(
    ctx: _Ctx,
    case: Any,
    *,
    llm: Any,
    mode: str,
    recording: Any = None,
    reader_factory: Any = None,
    tool_limits: ContextLimits | None = None,
    verifier: Any = None,
    sink: list[Scored] | None = None,
) -> int:
    report, run = _evaluate(
        ctx,
        case,
        llm=llm,
        mode=mode,
        recording=recording,
        reader_factory=reader_factory,
        tool_limits=tool_limits,
        verifier=verifier,
    )
    return _present(ctx, case, report, run, tools=reader_factory is not None, sink=sink)


def _present(
    ctx: _Ctx,
    case: Any,
    report: Any,
    run: Any,
    *,
    tools: bool,
    sink: list[Scored] | None,
) -> int:
    """Guarda la celda, imprime el informe y las compuertas, y da el código de salida."""
    harness = ctx.harness
    if sink is not None:
        sink.append(_score(case, run, tools=tools, mode=report.mode, config_name=_cell_name(ctx)))
    ctx.reports.append(report)
    ctx.say(harness.to_json(report), end="")
    hits = ctx.banco.gate_hits(case, report)
    for hit in hits:
        ctx.warn(f"compuerta {hit.code}: {hit.detail}")
    if ctx.request.compare:
        baseline = _load_report(harness, Path(ctx.request.compare))
        reason = harness.criterion_mismatch(report, baseline)
        ctx.say(
            f"\nVeredicto frente a {ctx.request.compare}: "
            f"{harness.compare(report, baseline).value}" + (f": {reason}" if reason else "")
        )
    if ctx.request.strict and hits:
        return 1
    return 0


def _evaluate(
    ctx: _Ctx,
    case: Any,
    *,
    llm: Any,
    mode: str,
    recording: Any = None,
    reader_factory: Any = None,
    tool_limits: ContextLimits | None = None,
    verifier: Any = None,
) -> Any:
    return ctx.harness.evaluate_detail(
        case,
        llm=llm,
        policy=_case_policy(case),
        mode=mode,
        recording=recording,
        reader_factory=reader_factory,
        tool_limits=tool_limits,
        verifier=verifier,
        guide=_persona_guide(),
        diff_strategy=_case_diff_strategy(ctx, case),
        batch_max_chars=_case_batch_chars(ctx, case),
        budget_total=_case_budget(case),
        # En replay no hay proveedor al que esperar: un fallo transitorio grabado
        # se reintenta al instante, como ya hace el grafo (`skip_replay_waits`).
        sleep=(lambda _seconds: None) if mode == "replay" else None,
    )


def _case_diff_strategy(ctx: _Ctx, case: Any) -> str:
    """`scope.diff_strategy` del caso manda sobre la fábrica (070 C2).

    Un caso que necesita partirse en lotes lo declara en su `labels.yaml`; el
    resto sigue con el camino de la fábrica. Un valor que no es una estrategia
    conocida se rechaza aquí: dentro del grafo caería a `entero` en silencio y el
    caso mediría un camino que no declara.
    """
    value = case.scope.get("diff_strategy")
    if value is None:
        return str(ctx.banco.factory_config().diff_strategy)
    if not isinstance(value, str) or value not in ("entero", "auto"):
        raise EvalRefused(
            f"el caso {case.name} declara diff_strategy={value!r}; vale 'entero' o 'auto'"
        )
    return value


def _case_batch_chars(ctx: _Ctx, case: Any) -> int:
    """`scope.batch_max_chars` del caso manda sobre la fábrica (070 C2).

    Un tope bajo parte el diff en varios lotes sin inflar el caso: lo que se mide
    es la forma del PR grande, no el tamaño del fichero.
    """
    value = case.scope.get("batch_max_chars")
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return int(ctx.banco.factory_config().batch_max_chars)


def _case_budget(case: Any) -> int:
    """`scope.budget_tokens_per_pr` del caso, o el de la fábrica (070 C2).

    Hace falta en cuanto el caso se parte en grupos: sin presupuesto no se lanza
    ningún par y la corrida sale vacía sin decirlo.
    """
    value = case.scope.get("budget_tokens_per_pr")
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return Settings().llm_budget_tokens_per_pr


def _case_policy(case: Any) -> PolicyEngine:
    """Politica del caso: la versionada. Desde 012 el `scope` no recorta por numero."""
    return load_policy(Settings().autonomy_policy)


def _live_llm(ctx: _Ctx, *, recording: Any, role: str = ROLE, tracker: Any = None) -> Any:
    settings = Settings()
    # `llm_reviewer_enabled` es un dial (040 D9): el eval no lo mira.
    registry = ModelRegistry.from_settings(settings, gated=False)
    port = registry.port_for(role)
    if port is None:
        raise EvalRefused(
            f"El rol {role!r} no tiene modelo en el registro (models_registry): publica "
            "el modelo del rol, o pasa credenciales para `make eval RECORD=1`."
        )
    if recording is None:
        return port
    return ctx.harness.RecordingLlm(port, recording, role=role, tracker=tracker)


class _ProgressLlm:
    """Envuelve el puerto de grabacion y deja una linea por llamada en stderr.

    Una regrabacion tarda minutos sin ninguna senal intermedia; esto dice por
    donde va (llamadas y tokens) sin tocar la grabacion ni el informe.
    """

    def __init__(self, inner: Any, *, role: str, err: TextIO) -> None:
        self._inner = inner
        self._role = role
        self._err = err
        self._calls = 0

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def complete(self, **kwargs: Any) -> Any:
        reply = self._inner.complete(**kwargs)
        self._calls += 1
        print(
            f"  [{self._calls}] {self._role}: {reply.total_tokens} tokens "
            f"(finish={reply.finish_reason or '?'})",
            file=self._err,
            flush=True,
        )
        return reply


def _config_dict(config: Any) -> dict[str, object]:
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
    ctx: _Ctx,
    settings: Settings,
    *,
    command: str,
    config: dict[str, object],
    scored: list[Scored],
) -> None:
    if not scored:
        return
    store = ctx.store
    if store is None:
        store = try_store(settings.database_url, timeout=1)
    if store is None:
        ctx.warn("la corrida no se guardó: la base no responde")
        return
    try:
        run_id = remember(
            store,
            mode="live" if ctx.request.mode in ("live", "record") else "replay",
            origin=ctx.request.origin,
            command=command,
            config=config,
            guide_hash=str(config.get("guide_sha256") or ""),
            scored=scored,
        )
    except Exception as exc:
        ctx.warn(f"la corrida no se guardó: {exc}")
        return
    ctx.run_id = run_id
    ctx.warn(f"corrida {run_id}")


def _scored_cell(banco: Any, case: Any, cell: Any, *, tools: bool) -> Scored:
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


def _load_report(harness: Any, path: Path) -> Any:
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
        repeated=tuple(data.get("repeated", [])),
        # Un baseline guardado antes de la 092 no lleva versión: es la 1.
        criterion=int(data.get("criterion", 1)),
    )


def promote(
    candidate_id: str,
    *,
    recordings: RecordingStore | None = None,
    root: Path | None = None,
) -> Path:
    """Escribe la candidata en su caso y la marca promovida (083 D4).

    Se niega si el caso ya no es el que se grabó: una grabación con otra huella
    no se reproduce y dejaría la guardia sin medida. Si no se puede marcar, el
    fichero vuelve a ser el de antes: oficial y sin marcar sería una base nueva
    que nadie sabe que lo es.
    """
    store = recordings or try_recordings(Settings().database_url)
    if store is None:
        raise EvalUnavailable("las grabaciones candidatas viven en Postgres y la base no responde")
    candidate = store.get(candidate_id)
    if candidate is None:
        raise EvalRefused(f"no existe la candidata {candidate_id}")
    if candidate.promoted_at is not None:
        raise EvalRefused(
            f"la candidata {candidate.id} ya se promovió el {candidate.promoted_at:%Y-%m-%d %H:%M}"
        )
    case_dir = (root or goldset_root()) / candidate.case_name
    if not (case_dir / "labels.yaml").is_file():
        raise EvalRefused(f"no está el caso {candidate.case_name} en {case_dir.parent}")
    harness, _banco = load_modules()
    current = harness.case_fingerprint(harness.load_case(case_dir))
    if current != candidate.case_fingerprint:
        raise EvalRefused(
            f"el caso {candidate.case_name} cambió desde que se grabó la candidata "
            f"({candidate.case_fingerprint} frente a {current}): vuelve a grabarlo"
        )
    target = case_dir / candidate.recording_name
    motivo = measure_recording(candidate.content, candidate.recording_name, case_dir)
    if motivo is not None:
        raise EvalRefused(
            f"la candidata {candidate.id} no se puede medir en {candidate.case_name}/"
            f"{candidate.recording_name}: {motivo}"
        )
    try:
        before = target.read_bytes() if target.is_file() else None
        target.write_text(candidate.dump(), encoding="utf-8")
    except OSError as exc:
        raise EvalRefused(f"no se pudo escribir {target.name} en el caso: {exc}") from exc
    _give_to_folder_owner(target)
    try:
        store.mark_promoted(candidate.id)
    except Exception as exc:
        try:
            _restore(target, before)
        except OSError as undo:
            raise EvalUnavailable(
                f"la base no responde y {target.name} ya está escrito en el caso sin poder "
                f"deshacerlo ({undo}): recupéralo con git"
            ) from exc
        raise EvalUnavailable(
            "la base no responde: la candidata sigue sin ser oficial y el caso queda como estaba"
        ) from exc
    return target


def _restore(path: Path, before: bytes | None) -> None:
    if before is None:
        path.unlink()
    else:
        path.write_bytes(before)


def _give_to_folder_owner(path: Path) -> None:
    """`web` corre como root: el fichero queda del dueño de la carpeta del caso."""
    folder = path.parent.stat()
    try:
        os.chown(path, folder.st_uid, folder.st_gid)
    except OSError:
        return


# Hallazgos que el verificador juzga por caso, como `run_case` por defecto.
VERIFIER_MAX_FINDINGS = 5


def estimate(request: EvalRequest) -> dict[str, object]:
    """Cuántas llamadas al modelo costará la petición, sin llamarlo (083 D2).

    Un *replay* (también con una candidata) y el banco no gastan. Medir en vivo o
    grabar cuesta una llamada del revisor por lote, con la misma partición del
    grafo. Es una cota por abajo: un lote que el modelo no cierra se parte en dos,
    y con herramientas cada lote es al menos un turno. El verificador juzga como
    mucho cinco hallazgos por caso.
    """
    spends = request.mode in ("live", "record")
    if spends and request.config == CONFIG_GRAFO:
        return _graph_estimate(request)
    if spends and request.config == CONFIG_COMPLETA:
        return _completa_estimate(request)
    if not spends:
        return {
            "spends": False,
            "cases": len(_case_dirs(request.cases)) if not request.candidate else 1,
            "reviewer_calls": 0,
            "verifier_calls_max": 0,
            "calls": 0,
            "at_least": False,
            "detail": [],
        }
    harness, banco = load_modules()
    ctx = _Ctx(
        request=request,
        harness=harness,
        banco=banco,
        out=sys.stdout,
        err=sys.stderr,
        store=None,
        progress=None,
    )
    detail: list[dict[str, object]] = []
    for case_dir in _case_dirs(request.cases):
        case = harness.load_case(case_dir)
        detail.append({"case": case.name, "batches": _planned_batches(ctx, case)})
    reviewer = sum(int(str(item["batches"])) for item in detail)
    verifier = VERIFIER_MAX_FINDINGS * len(detail) if request.verifier else 0
    return {
        "spends": True,
        "cases": len(detail),
        "reviewer_calls": reviewer,
        "verifier_calls_max": verifier,
        "calls": reviewer + verifier,
        "at_least": True,
        "detail": detail,
    }


def _graph_estimate(request: EvalRequest) -> dict[str, object]:
    """Cota por abajo del grafo de producción, sin llamar al modelo (088 AF3).

    Los tres pasos del orquestador y una llamada por lote de al menos una
    persona. Cuántas personas despacha `select` no se sabe sin preguntarle: el
    detalle da el máximo, las que tienen modelo. El verificador va aparte:
    `verifier_calls_max` suma los **sitios** que admite el tope de cada caso
    (ADR-0089); cada uno puede leer en varios turnos.
    """
    from agent_review.adapters.llm_reviewer import count_batches
    from agent_review.scope import merge_file_classes, merge_ignore_patterns, prioritize_diff

    harness, _banco = load_modules()
    detail: list[dict[str, object]] = []
    verifier = 0
    for case_dir in _case_dirs(request.cases):
        case = harness.load_case(case_dir)
        settings = graph_settings(case)
        registry = ModelRegistry.from_settings(settings, gated=False)
        diff, _coverage = prioritize_diff(
            case.diff, merge_ignore_patterns(settings.scope_ignore), merge_file_classes(None)
        )
        batches = max(count_batches(diff, settings.llm_batch_max_chars), 1)
        steps = 3 if registry.model_for("orchestrator") else 0
        if registry.model_for("verifier"):
            verifier += settings.verifier_max_findings
        detail.append(
            {
                "case": case.name,
                "batches": batches,
                "orchestrator_steps": steps,
                "personas_max": sum(1 for role in REVIEW_ROLES if registry.model_for(role)),
            }
        )
    reviewer = sum(int(str(item["batches"])) for item in detail)
    steps_total = sum(int(str(item["orchestrator_steps"])) for item in detail)
    return {
        "spends": True,
        "cases": len(detail),
        "reviewer_calls": reviewer,
        "orchestrator_calls": steps_total,
        "verifier_calls_max": verifier,
        "calls": reviewer + steps_total,
        "at_least": True,
        "detail": detail,
    }


class _DryLlm:
    """Modelo que no encuentra nada y cuenta las llamadas: el ensayo de `completa`."""

    def __init__(self, calls: list[str], role: str) -> None:
        self._calls = calls
        self._role = role

    def complete(self, **_kwargs: Any) -> Any:
        from agent_review.ports.llm import LlmReply

        self._calls.append(self._role)
        return LlmReply(text=json.dumps({"findings": []}))


def _completa_estimate(request: EvalRequest) -> dict[str, object]:
    """Cota por abajo de la grabación completa, sin llamar al modelo (088 AF13).

    Ensaya el grafo en el modo completa con un modelo que no encuentra nada: la
    puerta, el reparto en lotes y las personas despachadas son las de verdad, y
    cada persona hace una llamada por lote. Lo que no se sabe sin el modelo es el
    resto: los turnos de herramientas y el verificador, que juzga cada hallazgo
    candidato sin tope.
    """
    harness, _banco = load_modules()
    detail: list[dict[str, object]] = []
    for case_dir in _case_dirs(request.cases):
        case = harness.load_case(case_dir)
        settings = graph_settings(case)
        registry = ModelRegistry.from_settings(settings, gated=False)
        calls: list[str] = []
        models = harness.CaseModels(
            dict(registry.roles), lambda role, calls=calls: _DryLlm(calls, role)
        )
        run = harness.run_graph_case(case, settings=settings, models=models, completa=True)
        personas = sorted(role for role in (run.roster or {}) if registry.model_for(role))
        detail.append(
            {
                "case": case.name,
                "personas": len(personas),
                "roster": personas,
                "orchestrator_calls": calls.count("orchestrator"),
                "reviewer_calls": sum(1 for role in calls if role not in ("orchestrator",)),
                "calls": len(calls),
            }
        )
    reviewer = sum(int(str(item["reviewer_calls"])) for item in detail)
    steps_total = sum(int(str(item["orchestrator_calls"])) for item in detail)
    return {
        "spends": True,
        "cases": len(detail),
        "personas": sum(int(str(item["personas"])) for item in detail),
        "reviewer_calls": reviewer,
        "orchestrator_calls": steps_total,
        # Sin tope: una por candidato, y los candidatos no se saben sin el modelo.
        "verifier_calls_max": None,
        "calls": reviewer + steps_total,
        "at_least": True,
        "detail": detail,
    }


def _planned_batches(ctx: _Ctx, case: Any) -> int:
    """Lotes del revisor en este caso: grupos de `auto`, o lotes del diff entero."""
    from agent_review.adapters.llm_reviewer import count_batches
    from agent_review.scope import merge_file_classes, merge_ignore_patterns, prioritize_diff

    batch_chars = _case_batch_chars(ctx, case)
    strategy = _case_diff_strategy(ctx, case)
    if strategy == "auto":
        config = replace(
            ctx.banco.factory_config(), diff_strategy="auto", batch_max_chars=batch_chars
        )
        groups = int(ctx.banco.planned_groups(case, config))
        if groups:
            return groups
    raw = ctx.harness.CaseVcs(case).get_diff(case.repo, case.pr_id)
    diff, _coverage = prioritize_diff(raw, merge_ignore_patterns(""), merge_file_classes(None))
    return max(count_batches(diff, batch_chars), 1)


# --- Lo que el escritorio enseña del gold set (083 GE9, GE11, GE12) ----------

# Líneas de la diferencia de una candidata que viajan al escritorio.
DIFF_LINES = 400


def case_overview(case_dir: Path) -> dict[str, object]:
    """Tamaño, etiquetas y grabaciones versionadas de un caso, y si su huella casa.

    Las grabaciones versionadas no guardan ni la fecha ni el modelo (enmienda de
    la spec): solo si siguen siendo de este caso.
    """
    harness, _banco = load_modules()
    case = harness.load_case(case_dir)
    fingerprint = harness.case_fingerprint(case)
    recordings: list[dict[str, object]] = []
    for path in sorted(case_dir.glob("recorded*.json")):
        try:
            recording = harness.Recording.load(path)
        except Exception as exc:
            recordings.append({"name": path.name, "error": str(exc)})
            continue
        recordings.append(
            {
                "name": path.name,
                "fingerprint_ok": recording.case_fingerprint == fingerprint,
                "calls": _calls(recording),
            }
        )
    return {
        "size": case.size,
        "labels": {
            "expected": len(case.expected),
            "must_not_report": len(case.must_not_report),
            "acceptable": len(case.acceptable),
        },
        "fingerprint": fingerprint,
        "recordings": recordings,
    }


def _calls(recording: Any) -> int:
    return len(recording.order) if recording.order is not None else len(recording.calls)


def candidate_diff(
    candidate: Candidate,
    *,
    root: Path | None = None,
    candidates: Sequence[Candidate] | None = None,
) -> dict[str, object]:
    """La candidata frente a la grabación versionada del mismo nombre (093 D5, D6, D8)."""
    import difflib

    harness, _banco = load_modules()
    case_dir = (root or goldset_root()) / candidate.case_name
    versioned = case_dir / candidate.recording_name
    fingerprint_ok: bool | None = None
    if (case_dir / "labels.yaml").is_file():
        current = harness.case_fingerprint(harness.load_case(case_dir))
        fingerprint_ok = current == candidate.case_fingerprint
    ours = candidate.dump()
    measurable: bool | None = None
    measure_error = ""
    if fingerprint_ok is True:
        motivo = measure_recording(candidate.content, candidate.recording_name, case_dir)
        measure_error = motivo or ""
        measurable = motivo is None
    body: dict[str, object] = {
        "candidate": candidate.summary(),
        "fingerprint_ok": fingerprint_ok,
        "measurable": measurable,
        "measure_error": measure_error,
        "code_matches": None,
        "official": None,
        "promote": f"make eval-promover CANDIDATA={candidate.id}",
        "versioned": None,
        "same": False,
        "diff": [],
        "diff_truncated": False,
    }
    if not versioned.is_file():
        return body
    theirs = versioned.read_text(encoding="utf-8")
    lines = list(
        difflib.unified_diff(
            theirs.splitlines(),
            ours.splitlines(),
            fromfile=f"{candidate.case_name}/{candidate.recording_name} (versionada)",
            tofile=f"{candidate.case_name}/{candidate.recording_name} ({candidate.id})",
            lineterm="",
        )
    )
    body["versioned"] = {
        "name": versioned.name,
        "calls": _calls(harness.Recording.load(versioned)),
    }
    body["same"] = theirs == ours
    body["diff"] = lines[:DIFF_LINES]
    body["diff_truncated"] = len(lines) > DIFF_LINES
    body["official"] = _official_of(candidate, theirs, candidates or ())
    return body


def _official_of(
    candidate: Candidate, official_bytes: str, candidates: Sequence[Candidate]
) -> dict[str, object] | None:
    """La candidata cuyo contenido es el fichero oficial de este caso (093 D6, D8).

    «Oficial» es la que está en el caso: si ninguna candidata coincide con los
    bytes, la oficial no salió de aquí y no se sabe su fecha. Se devuelve la más
    reciente de las que coinciden, que es la que se puede comparar con esta.
    """
    if candidate.dump() == official_bytes:
        return {"id": candidate.id, "created_at": candidate.summary()["created_at"]}
    matches = [
        other
        for other in candidates
        if other.id != candidate.id
        and other.case_name == candidate.case_name
        and other.recording_name == candidate.recording_name
        and other.dump() == official_bytes
    ]
    if not matches:
        return None
    newest = max(matches, key=lambda item: item.created_at)
    return {"id": newest.id, "created_at": newest.summary()["created_at"]}


def compare_runs(current: Any, baseline: Any) -> list[dict[str, object]]:
    """Celda a celda con `compare()`: lo que `EVAL_COMPARE` hace contra un fichero.

    Una celda sin informe en alguno de los dos no tiene veredicto: una medida
    inválida no se convierte en «no concluyente». Dos informes medidos con
    criterios distintos sí lo son, y `reason` lo dice (092 D6).
    """
    from agent_review.eval_score import _report_from

    harness, _banco = load_modules()
    theirs = {(cell.case_name, cell.config_name): cell for cell in baseline.cells}
    rows: list[dict[str, object]] = []
    for cell in current.cells:
        other = theirs.get((cell.case_name, cell.config_name))
        row: dict[str, object] = {
            "case": cell.case_name,
            "config": cell.config_name,
            "recall": _recall(cell.report),
            "baseline_recall": _recall(other.report if other else None),
            "verdict": "",
            "reason": "",
        }
        if other is None:
            row["reason"] = "la otra corrida no tiene esta celda"
        elif cell.report is None or other.report is None:
            row["reason"] = "una de las dos celdas no tiene medida"
        else:
            ours = _report_from(harness, cell.report)
            reference = _report_from(harness, other.report)
            row["verdict"] = harness.compare(ours, reference).value
            row["reason"] = harness.criterion_mismatch(ours, reference)
        rows.append(row)
    return rows


def _recall(report: Mapping[str, Any] | None) -> object:
    if not report:
        return None
    metrics = report.get("metrics")
    return metrics.get("recall") if isinstance(metrics, Mapping) else None
