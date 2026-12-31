"""El `juez`: mide la rama de una sesión en casos que Claude no ha visto (090 D5–D7).

Este proceso es root y es el único que abre los casos apartados. Puntúa con el código de
su imagen, que es el de `main`. El grafo de la rama lo corre un hijo sin privilegios
(`judge_run`), que recibe un caso sin etiquetas y devuelve hallazgos.

Los dos lados corren con la configuración publicada: la pregunta es si la propuesta mejora lo
que hay funcionando, no la fábrica. Se lee una vez, al empezar.

El orden ahorra: primero los casos vistos y, solo si ahí mejora, los apartados. Las pasadas
de referencia se guardan y se reutilizan mientras no cambien el grafo de `main` ni lo publicado.

Nada de aquí escribe en un log qué caso se mide: un apartado no puede nombrarse.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import logging
import shutil
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Protocol

from agent_review.analyst.autonomy import has_settings, with_proposal
from agent_review.analyst.guard import checked_ref, run_git
from agent_review.analyst.judge_run import (
    CODES,
    GRAPH_PATHS,
    HARNESS_PATHS,
    ChildFailed,
    export_tree,
    strip_case,
)
from agent_review.analyst.judge_store import JudgementStore, JudgeRequest
from agent_review.analyst.model import (
    SESSION_ID,
    AnalystError,
    SessionCancelled,
    Usage,
)
from agent_review.analyst.ports import GatewayAdmin, GatewayGrant
from agent_review.analyst.verdict import (
    BETTER,
    COUNTS,
    INVALID,
    PASSES,
    SMALL_SAMPLE,
    GroupScore,
    NoiseRule,
    Verdict,
    add_usage,
    conclude,
    not_judged,
    score_group,
)
from agent_review.domain.models import Finding
from agent_review.eval_runs import measure_digest
from agent_review.panel_config import apply_document
from agent_review.settings import Settings

logger = logging.getLogger(__name__)

CANDIDATES_DIR = "tests/eval/candidatas"
# Cambian lo que devuelve una pasada de referencia sin estar en el paquete.
_REFERENCE_PATHS = (*GRAPH_PATHS, "tests/eval/harness.py", "tests/eval/examen.py")
# Pasadas a la vez. En serie, una sesión entera serían más de cinco horas.
PARALLEL = 3
# Una pasada fallida se repite: el proveedor corta a veces y tirarlo todo sale más caro.
ATTEMPTS = 3
# Antes de repetirla: su límite es por minuto, e insistir al momento gasta los intentos.
RETRY_WAIT_S = 60.0
# Una clave por fase. De sobra para la más larga: quien corta antes es el tope.
KEY_TTL_S = 12 * 3600.0
# Cada cuánto avisa de que sigue vivo.
BEAT_S = 10.0
ANSWER_ATTEMPTS = 30
ANSWER_WAIT_S = 10.0
DETAIL_CHARS = 200

SEEN = "vistos"
HELD = "apartados"


class Child(Protocol):
    def run(
        self,
        *,
        tree: Path,
        harness: Path,
        case: Path,
        published: Mapping[str, Any],
        candidate: Mapping[str, Any] | None,
        grant: GatewayGrant,
        stop: Callable[[], bool],
    ) -> list[Finding]: ...


# Escribe los apartados en un directorio vacío, solo de root, y devuelve el de cada uno.
HeldCases = Callable[[Path], list[Path]]


@dataclass(frozen=True)
class Baseline:
    """Lo publicado que lee el grafo, y su revisión."""

    revision: int
    values: dict[str, Any]


@dataclass(frozen=True)
class JudgeTools:
    """Lo que el `juez` usa de `tests/eval` de su imagen, y de los casos."""

    # (caso con etiquetas, hallazgos) → recuentos de `COUNTS`.
    count: Callable[[Path, list[Finding]], dict[str, int]]
    noise: NoiseRule
    # Lee un YAML de configuración candidata y lo valida encima de lo publicado.
    load_candidate: Callable[[Path, Mapping[str, Any]], dict[str, Any]]
    # Llamadas de una pasada de esos casos, según sus grabaciones.
    recorded_calls: Callable[[Sequence[Path]], int]
    seen_cases: Callable[[], list[Path]]
    held_cases: HeldCases
    # Huella del código que puntúa: es el de la imagen, no el de la base de la rama.
    scorer: str = ""
    # Si el árbol de la base es el mismo código que corre en esta imagen.
    deployed: Callable[[Path], bool] = lambda _base: False


@dataclass(frozen=True)
class _Bench:
    """Los árboles y la candidata de una sesión."""

    work: Path
    base: Path
    head: Path
    key: str
    baseline: Baseline
    candidate: dict[str, Any] | None


@dataclass
class _Purse:
    """Lo que queda del tope y lo gastado."""

    limit: int
    usage: Usage = field(default_factory=Usage)

    @property
    def left(self) -> int:
        return max(self.limit - self.usage.calls, 0)


@dataclass
class _Meter:
    """La clave de una fase y lo último que se sabe de su gasto."""

    key_id: str
    usage: Usage = field(default_factory=Usage)


class _Invalid(Exception):
    """El grupo no se pudo medir. Su texto se puede enseñar."""


@dataclass(frozen=True)
class Judge:
    store: JudgementStore
    gateway: GatewayAdmin
    outbox: Path
    tools: JudgeTools
    baseline: Callable[[], Baseline]
    # Un hijo nuevo para el directorio de trabajo de la sesión.
    child: Callable[[Path], Child]
    # Mata lo que quede del usuario del hijo.
    sweep: Callable[[], None] = lambda: None
    parallel: int = PARALLEL
    sleep: Callable[[float], None] = time.sleep
    retry_wait_s: float = RETRY_WAIT_S
    # Vacío si el hijo puede arrancar; si no, el motivo (su red aún no está cerrada).
    fenced: Callable[[], str] = lambda: ""

    def poll_once(self) -> bool:
        """Atiende un encargo, si lo hay. Siempre contesta algo."""
        request = self.store.claim()
        if request is None:
            return False
        try:
            verdict = self.judge(request)
        except SessionCancelled:
            logger.info("Encargo %s: ya nadie lo espera", request.session_id)
            return True
        except AnalystError as exc:
            verdict = not_judged(str(exc))
        except Exception as exc:
            # Solo la clase: el texto podría citar un caso apartado.
            kind = type(exc).__name__
            logger.error("Fallo inesperado al juzgar %s: %s", request.session_id, kind)
            verdict = not_judged(f"fallo inesperado del juez ({kind})")
        self._answer(request, verdict)
        logger.info("Encargo %s: %s", request.session_id, verdict.verdict)
        return True

    def _answer(self, request: JudgeRequest, verdict: Verdict) -> None:
        """Un veredicto son horas y miles de llamadas: se insiste un rato."""
        for attempt in range(1, ANSWER_ATTEMPTS + 1):
            try:
                self.store.spend(request.session_id, verdict.usage.calls)
                self.store.answer(request.session_id, verdict)
                return
            except AnalystError as exc:
                if attempt == ANSWER_ATTEMPTS:
                    raise
                logger.warning("No se pudo contestar %s: %s", request.session_id, exc)
                self.sleep(ANSWER_WAIT_S)

    def judge(self, request: JudgeRequest) -> Verdict:
        if SESSION_ID.fullmatch(request.session_id) is None:
            raise AnalystError("el encargo no nombra una sesión")
        if request.protected:
            return not_judged("la rama toca lo que decide la medida: la revisa una persona")
        if missing := self.fenced():
            raise AnalystError(missing)
        purse = _Purse(request.max_calls)
        # `private` es solo de root: el hijo no entra. `work`, legible y sin una etiqueta.
        private = Path(tempfile.mkdtemp(prefix="juez-privado-"))
        work = Path(tempfile.mkdtemp(prefix="juez-"))
        work.chmod(0o755)
        try:
            bench = self._bench(request, work, private)
            if bench is None:
                return not_judged("la rama no cambia el grafo ni trae una candidata que medir")
            try:
                verdict = self._measure(request, bench, purse, private)
            except SessionCancelled:
                raise
            except Exception as exc:
                # Lo gastado cuenta aunque no haya veredicto: de ahí sale el tope diario.
                logger.error("No se pudo juzgar %s: %s", request.session_id, type(exc).__name__)
                verdict = not_judged(_reason(exc))
            return replace(
                verdict,
                usage=purse.usage,
                proposal=bench.candidate or {},
                deployed=self.tools.deployed(bench.base),
                config_revision=bench.baseline.revision,
            )
        finally:
            self.sweep()
            shutil.rmtree(work, ignore_errors=True)
            shutil.rmtree(private, ignore_errors=True)

    # --- La medida --------------------------------------------------------------------

    def _measure(
        self, request: JudgeRequest, bench: _Bench, purse: _Purse, private: Path
    ) -> Verdict:
        seen = self._group(request, bench, purse, self.tools.seen_cases(), SEEN)
        if seen.verdict != BETTER:
            reason = seen.reason or "en los casos vistos no mejora: los apartados no se miden"
            return Verdict(seen.verdict, reason, seen=seen)
        target = private / HELD
        target.mkdir()
        try:
            cases = self.tools.held_cases(target)
            reason = "no hay casos apartados con los que juzgar"
        except AnalystError as exc:
            cases, reason = [], str(exc)
        if not cases:
            # Los vistos ya están pagados: se enseñan, y sin apartados no es una mejora.
            return Verdict(SMALL_SAMPLE, reason, seen=seen)
        try:
            held = self._group(request, bench, purse, cases, HELD)
        except SessionCancelled:
            raise
        except Exception as exc:
            # Tampoco aquí se tira lo que ya se midió en los vistos.
            logger.error("Apartados de %s sin medir: %s", request.session_id, type(exc).__name__)
            held = GroupScore(INVALID, cases=len(cases), reason=f"{HELD}: {_reason(exc)}")
        return Verdict(conclude(seen, held), held.reason, seen=seen, held=held)

    def _group(
        self, request: JudgeRequest, bench: _Bench, purse: _Purse, cases: list[Path], name: str
    ) -> GroupScore:
        everyone = list(range(len(cases)))
        try:
            keys = [_case_key(case) for case in cases]
            stored = [self._saved(bench.key, key) for key in keys]
            missing = [index for index in everyone if len(stored[index]) < PASSES]
            self._afford(purse, len(cases) + len(missing))
            stripped = [
                strip_case(case, bench.work / f"{name}-{index}") for index, case in enumerate(cases)
            ]
            phase = _Phase(self, request, bench, purse, cases, stripped, name)
            for index, passes in phase.run(missing, current=True).items():
                stored[index] = passes
                self._save(bench.key, keys[index], passes)
            candidate = phase.run(everyone, current=False)
        except _Invalid as exc:
            return GroupScore(INVALID, cases=len(cases), reason=f"{name}: {exc}")
        return score_group(
            [[stored[index][turn] for index in everyone] for turn in range(PASSES)],
            [[candidate[index][turn] for index in everyone] for turn in range(PASSES)],
            noise_rule=self.tools.noise,
        )

    def _saved(self, key: str, case: str) -> list[dict[str, int]]:
        """Sin la caché se mide otra vez, si cabe en el tope."""
        try:
            return self.store.reference(key, case)
        except AnalystError as exc:
            logger.warning("Sin las pasadas de referencia guardadas: %s", exc)
            return []

    def _save(self, key: str, case: str, passes: list[dict[str, int]]) -> None:
        """Es solo una caché: que falle no tira una medida ya pagada."""
        try:
            self.store.keep_reference(key, case, passes)
        except AnalystError as exc:
            logger.warning("Sin guardar unas pasadas de referencia: %s", exc)

    def _afford(self, purse: _Purse, sides: int) -> None:
        """No empezar lo que no cabe: medio grupo se paga y no dice nada."""
        seen = self.tools.seen_cases()
        need = round(self.tools.recorded_calls(seen) / max(len(seen), 1) * PASSES * sides)
        if need > purse.left:
            raise _Invalid(
                f"medirlos son unas {need} llamadas y quedan {purse.left} del tope del juez"
            )

    # --- La preparación ---------------------------------------------------------------

    def _bench(self, request: JudgeRequest, work: Path, private: Path) -> _Bench | None:
        """Los dos árboles y la candidata. `None` si no hay nada que medir."""
        base, head = request.base_sha, request.head_sha
        ref = checked_ref(request.session_id)
        found = run_git(self.outbox, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}")
        if not head or found.out.decode("ascii", errors="replace").strip() != head:
            raise AnalystError("la rama que hay que juzgar no ha pasado la comprobación")
        baseline = self.baseline()
        candidate = self._candidate(request, private, baseline)
        graph = run_git(self.outbox, "diff", "--quiet", base, head, "--", *GRAPH_PATHS)
        if graph.code not in (0, 1):
            raise AnalystError("no se pudo comparar la rama con su base")
        if graph.code == 0:
            if candidate is None:
                return None
            unchanged = with_proposal(baseline.values, candidate) == baseline.values
            if has_settings(candidate) and unchanged:
                raise AnalystError("lo publicado ya tiene los ajustes que propone")
        return _Bench(
            work=work,
            base=export_tree(self.outbox, base, HARNESS_PATHS, work / "base"),
            head=export_tree(self.outbox, head, GRAPH_PATHS, work / "rama"),
            key=self._reference_key(base, baseline),
            baseline=baseline,
            candidate=candidate,
        )

    def _candidate(
        self, request: JudgeRequest, private: Path, baseline: Baseline
    ) -> dict[str, Any] | None:
        listed = run_git(
            self.outbox,
            "diff",
            "--name-only",
            "--no-renames",
            "--diff-filter=AM",
            "-z",
            request.base_sha,
            request.head_sha,
            "--",
            CANDIDATES_DIR,
        )
        if listed.code != 0:
            raise AnalystError("no se pudo leer qué candidatas trae la rama")
        paths = [p for p in listed.out.decode("utf-8", errors="replace").split("\0") if p]
        names = {Path(path).stem: path for path in paths if path.endswith(".yaml")}
        if request.candidate and request.candidate not in names:
            raise AnalystError("la candidata que nombra la sesión no está en la rama")
        if not names:
            return None
        if not request.candidate and len(names) > 1:
            raise AnalystError("la rama trae varias candidatas y la sesión no dice cuál es")
        name = request.candidate or next(iter(names))
        blob = run_git(self.outbox, "cat-file", "blob", f"{request.head_sha}:{names[name]}")
        if blob.code != 0:
            raise AnalystError("no se pudo leer la candidata de la rama")
        copy = private / "candidata.yaml"
        copy.write_bytes(blob.out)
        try:
            loaded = self.tools.load_candidate(copy, baseline.values)
        except Exception as exc:
            logger.warning("Candidata de %s rechazada: %s", request.session_id, type(exc).__name__)
            # `CandidataError` es un `ValueError` y su texto es para enseñarlo.
            # Copia claves del YAML de Claude: en una línea y corto.
            text = " ".join(str(exc).split())[:DETAIL_CHARS]
            detail = f": {text}" if isinstance(exc, ValueError) else ""
            raise AnalystError(f"la candidata no vale{detail}") from None
        finally:
            copy.unlink()
        return {**loaded, "name": name}

    def _reference_key(self, base: str, baseline: Baseline) -> str:
        """Cambia si cambia algo de lo que corre una pasada de referencia o de lo que la puntúa.

        El código sale de la base de la rama; los ajustes, de lo publicado; y lo que puntúa,
        de la imagen: entre un merge y el siguiente despliegue no son la misma versión. La
        revisión no entra: publicar algo que el grafo no lee no obliga a medir otra vez.
        """
        found = run_git(self.outbox, "ls-tree", base, "--", *_REFERENCE_PATHS)
        if found.code != 0 or not found.out:
            raise AnalystError("no se pudo leer la base de la rama")
        published = json.dumps(baseline.values, sort_keys=True, ensure_ascii=False)
        parts = (found.out, self.tools.scorer.encode(), published.encode())
        return hashlib.sha256(b"\0".join(parts)).hexdigest()


@dataclass(frozen=True)
class _Phase:
    """Las pasadas de un lado de un grupo, varias a la vez."""

    judge: Judge
    request: JudgeRequest
    bench: _Bench
    purse: _Purse
    cases: list[Path]
    stripped: list[Path]
    name: str

    def run(self, wanted: list[int], *, current: bool) -> dict[int, list[dict[str, int]]]:
        """Cada fase tiene su clave en la pasarela: así se sabe lo que costó, sin que lo
        diga el hijo."""
        if not wanted:
            return {}
        if self.purse.left < 1:
            raise _Invalid("se ha agotado el tope del juez")
        side = "versión de ahora" if current else "propuesta"
        gateway = self.judge.gateway
        meter = _Meter(f"{self.request.session_id}-juez-{self.name}-{side[0]}")
        grant = gateway.open(meter.key_id, max_calls=self.purse.left, ttl_s=KEY_TTL_S)
        stop = threading.Event()
        child = self.judge.child(self.bench.work)
        jobs = [index for _turn in range(PASSES) for index in wanted]
        try:
            with ThreadPoolExecutor(self.judge.parallel) as pool:
                futures = [
                    pool.submit(self._one, child, grant, index, current, stop) for index in jobs
                ]
                try:
                    self._follow(futures, f"{self.name}, {side}", meter)
                except BaseException:
                    stop.set()
                    raise
            self._check(futures, side)
        finally:
            self.judge.sweep()
            self.purse.usage = add_usage(self.purse.usage, self._close(meter))
            self._spend(self.purse.usage.calls)
        done: dict[int, list[dict[str, int]]] = {index: [] for index in wanted}
        for index, future in zip(jobs, futures, strict=True):
            done[index].append(future.result())
        return done

    def _one(
        self, child: Child, grant: GatewayGrant, index: int, current: bool, stop: threading.Event
    ) -> dict[str, int]:
        attempt = 0
        while True:
            attempt += 1
            if stop.is_set():
                raise SessionCancelled()
            try:
                findings = child.run(
                    tree=self.bench.base if current else self.bench.head,
                    harness=self.bench.base,
                    case=self.stripped[index],
                    published=self.bench.baseline.values,
                    candidate=None if current else self.bench.candidate,
                    grant=grant,
                    stop=stop.is_set,
                )
                return self.judge.tools.count(self.cases[index], findings)
            except ChildFailed:
                if attempt < ATTEMPTS:
                    stop.wait(self.judge.retry_wait_s)
                    continue
                stop.set()
                raise
            except Exception:
                stop.set()
                raise

    def _follow(self, futures: Sequence[Future[dict[str, int]]], what: str, meter: _Meter) -> None:
        """Da señales y apunta el gasto mientras haya pasadas en marcha. Si ya nadie espera,
        lo corta todo."""
        while True:
            self._read(meter)
            done = sum(future.done() for future in futures)
            text = f"El juez mide los {what}: {done} de {len(futures)}"
            try:
                waited_for = self.judge.store.beat(self.request.session_id, text)
            except AnalystError as exc:
                # Un corte de la base no tira lo ya pagado: si dura, quien espera se cansa.
                logger.warning("Sin avisar de %s por ahora: %s", self.request.session_id, exc)
                waited_for = True
            if not waited_for:
                raise SessionCancelled()
            if done == len(futures):
                return
            wait([future for future in futures if not future.done()], timeout=BEAT_S)

    @staticmethod
    def _check(futures: Sequence[Future[dict[str, int]]], side: str) -> None:
        """El motivo es el de la pasada que falló, no el de las que se cortaron por ella."""
        found = [exc for future in futures if (exc := future.exception()) is not None]
        real = [exc for exc in found if not isinstance(exc, SessionCancelled)]
        if not found:
            return
        first = real[0] if real else found[0]
        if isinstance(first, ChildFailed):
            raise _Invalid(f"una pasada de la {side} no valió: {CODES[first.code]}")
        if isinstance(first, AnalystError):
            raise first
        # Un hallazgo que casa un defecto y un señuelo a la vez (ADR-0025), sobre todo.
        raise _Invalid(f"una pasada de la {side} no se pudo puntuar")

    def _read(self, meter: _Meter) -> None:
        """Una fase dura horas: si el `juez` se reinicia a mitad, lo apuntado es lo que
        cuenta en el tope del día."""
        try:
            meter.usage = self.judge.gateway.usage(meter.key_id)
        except AnalystError as exc:
            logger.warning("Sin el gasto de %s por ahora: %s", meter.key_id, exc)
            return
        self._spend(self.purse.usage.calls + meter.usage.calls)

    def _spend(self, calls: int) -> None:
        try:
            self.judge.store.spend(self.request.session_id, calls)
        except AnalystError as exc:
            # La señal siguiente vuelve a escribirlo, y va acumulado.
            logger.warning("Sin apuntar el gasto de %s: %s", self.request.session_id, exc)

    def _close(self, meter: _Meter) -> Usage:
        try:
            final = self.judge.gateway.close(meter.key_id)
        except AnalystError as exc:
            # Sin la cuenta se da por gastado lo que podía: de menos rompería el tope diario.
            logger.warning("Sin el gasto de %s: %s", meter.key_id, exc)
            return Usage(calls=self.purse.left)
        # Una pasarela reiniciada dice cero: vale la cuenta mayor.
        return final if final.calls >= meter.usage.calls else meter.usage


def _reason(exc: Exception) -> str:
    """Solo un motivo escrito a propósito: otro texto podría citar un caso apartado."""
    return str(exc) if isinstance(exc, AnalystError) else "fallo inesperado del juez"


def _case_key(case: Path) -> str:
    """Cambia si cambia el caso o una sola de sus etiquetas. No contiene su nombre."""
    digest = hashlib.sha256()
    for path in sorted(case.rglob("*")):
        relative = path.relative_to(case).as_posix()
        # Las grabaciones no entran: el `juez` mide en vivo.
        if path.is_file() and not relative.startswith("recorded"):
            digest.update(f"{relative}\0{path.stat().st_size}\0".encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()


def _scorer_digest(harness: Path) -> str:
    """Lo que decide los recuentos: el harness y el `agent_review` de esta imagen."""
    import agent_review

    package = Path(agent_review.__file__).parent
    digest = hashlib.sha256(harness.read_bytes())
    for path in sorted(package.rglob("*.py")):
        digest.update(f"{path.relative_to(package).as_posix()}\0{path.stat().st_size}\0".encode())
        digest.update(path.read_bytes())
    return digest.hexdigest()


def _is_deployed(base: Path) -> bool:
    """La imagen del `juez` sale del mismo despliegue que el resto del stack."""
    return (
        measure_digest(
            base / "src" / "agent_review",
            base / "image" / "claude" / "skills" / "ce-code-review" / "references",
        )
        == measure_digest()
    )


def eval_tools(held_cases: HeldCases) -> JudgeTools:
    """Las herramientas de verdad: el harness de la imagen, que es el de `main`."""
    from agent_review.eval_jobs import GRAPH_RECORDING, load_modules
    from agent_review.goldset import goldset_root

    harness, _banco = load_modules()
    # `load_modules` deja `tests/eval` en el path.
    examen = importlib.import_module("examen")
    candidata = importlib.import_module("candidata")

    def count(case: Path, findings: list[Finding]) -> dict[str, int]:
        counts = harness.measure(harness.load_case(case), findings, mode="live").counts
        return {name: int(counts[name]) for name in COUNTS}

    def load_candidate(path: Path, published: Mapping[str, Any]) -> dict[str, Any]:
        loaded = candidata.load_candidata(path)
        # Un reparto de modelos puede valer sobre la fábrica y no sobre lo publicado.
        candidata.apply_candidata(apply_document(Settings(), published), loaded)
        return asdict(loaded)

    def recorded_calls(cases: Sequence[Path]) -> int:
        found = [case / GRAPH_RECORDING for case in cases]
        recordings = [harness.Recording.load(path) for path in found if path.is_file()]
        return sum(len(item.order or item.calls) for item in recordings)

    return JudgeTools(
        count=count,
        noise=examen.verdict_with_noise,
        load_candidate=load_candidate,
        recorded_calls=recorded_calls,
        seen_cases=lambda: sorted(p.parent for p in goldset_root().glob("*/labels.yaml")),
        held_cases=held_cases,
        scorer=_scorer_digest(Path(harness.__file__)),
        deployed=_is_deployed,
    )
