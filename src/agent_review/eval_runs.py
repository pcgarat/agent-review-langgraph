"""Corridas del gold set (069).

Una corrida es la foto de una medición: configuración, código, celdas del
matcher y una conclusión calculada. El matcher no vive aquí. Postgres es el
almacén de `web` y del worker; la memoria es la de los tests.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import secrets
import subprocess
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Protocol, runtime_checkable

logger = logging.getLogger(__name__)

RUN_CAP = 100
# Una corrida hecha con una grabación candidata no es la base de la guardia (083).
VERSIONADA = "versionada"
# La celda que sirve de base a un lanzamiento: el grafo de producción, que es lo
# que corre una review completa (`eval_jobs.CONFIG_GRAFO`). La de `fabrica` mide
# un solo revisor y no se compara con el grafo entero.
BASELINE_CELL = "grafo"
OUTPUT_CAP = 2_000
_LINE = 5
_INVISIBLE = frozenset({"local", "cruce", "ajeno"})
# Menos etiquetas esperadas que esto, sumando los casos de una corrida, y el rol
# sale `insuficiente`, sin veredicto (088 D5, AF8).
MIN_ROLE_LABELS = 5
# Los puntos de medida del informe (088 AF7): lo que encontró el grafo, lo que
# deja pasar la política y lo que entra en el cupo.
MOMENTS = ("merged", "policy", "published")
_WHITESPACE = re.compile(r"\s+")


class EvalRunUnavailable(Exception):
    """La base no responde. Quien mide decide si eso es un error."""


def normalize(text: str) -> str:
    """La misma forma canónica que el matcher: minúsculas y espacios colapsados."""
    return _WHITESPACE.sub(" ", text.lower()).strip()


def clip(text: str) -> str:
    if len(text) <= OUTPUT_CAP:
        return text
    return text[: OUTPUT_CAP - 1].rstrip() + "…"


def clip_trace(trace: Mapping[str, object] | None) -> dict[str, object] | None:
    """El recorrido de la ficha, con la salida de cada nodo cortada."""
    if not trace:
        return None
    nodes: list[dict[str, object]] = []
    raw_nodes = trace.get("nodes")
    if isinstance(raw_nodes, Sequence) and not isinstance(raw_nodes, str):
        for node in raw_nodes:
            if not isinstance(node, Mapping):
                continue
            item = dict(node)
            output = item.get("output")
            if isinstance(output, str):
                item["output"] = clip(output)
            nodes.append(item)
    state = trace.get("state")
    return {"nodes": nodes, "state": state if isinstance(state, str) else ""}


def code_digest(root: Path | None = None) -> str:
    """SHA-256 de los `.py` de `agent_review`, con la ruta como prefijo."""
    base = root or Path(__file__).resolve().parent
    digest = hashlib.sha256()
    _add_files(digest, base, base.rglob("*.py"), prefix="src/agent_review")
    return "sha256:" + digest.hexdigest()


def measure_digest(source: Path | None = None, references: Path | None = None) -> str:
    """Huella de lo que decide si una grabación se reproduce (093 D4).

    Suma a los `.py` los textos de fábrica que entran en los prompts: las guías
    de `personas/` y `references/` de la skill. `code_digest()` no los mira, y
    un cambio en una guía invalida una grabación igual que uno en el código. Es
    una huella aparte porque la de las corridas guardadas no puede cambiar.
    """
    if references is None:
        from agent_review.prompt_assembly import references_root

        references = references_root()
    base = source or Path(__file__).resolve().parent
    digest = hashlib.sha256()
    _add_files(digest, base, base.rglob("*.py"), prefix="src/agent_review")
    _add_files(digest, base, (base / "personas").glob("*.md"), prefix="src/agent_review")
    texts = [path for path in references.rglob("*") if path.suffix in {".md", ".json"}]
    _add_files(digest, references, texts, prefix="references")
    return "sha256:" + digest.hexdigest()


def _add_files(digest: hashlib._Hash, base: Path, paths: Iterable[Path], *, prefix: str) -> None:
    """Suma cada fichero con su ruta delante, siempre en el mismo orden."""
    for path in sorted(paths):
        digest.update(f"{prefix}/{path.relative_to(base).as_posix()}".encode())
        digest.update(b"\0")
        digest.update(path.read_bytes())
        digest.update(b"\0")


def git_commit(root: Path | None = None) -> str:
    """HEAD si este proceso ve un repositorio. Si no, vacío."""
    repo = root or Path(__file__).resolve().parents[2]
    try:
        out = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return ""
    if out.returncode != 0:
        return ""
    return out.stdout.strip()


def attribute(
    *,
    labels: Sequence[Mapping[str, object]],
    matched: Sequence[str],
    traps: Sequence[str],
    unmatched: Sequence[Mapping[str, object]],
    skipped: Mapping[str, str],
    declined: Sequence[str],
    roster: Mapping[str, str] | None,
    tools: bool,
    kept: Sequence[str] | None = None,
    shown: Sequence[str] | None = None,
    refuted: Sequence[str] = (),
    found_by: Mapping[str, str] | None = None,
) -> list[dict[str, str]]:
    """Una causa por etiqueta, la primera que aplica. Un acierto no es un fallo.

    `matched` son las etiquetas que casa `merged`. Si la corrida trae también las
    que casa lo que deja pasar la política (`kept`) y lo que entra en el cupo
    (`shown`), una etiqueta que `merged` casa y no llega a publicarse se pierde
    en un nodo (088 AF9): `verificador` si su hallazgo salió refutado (está en
    `refuted`) y la política lo tiró, `politica` si lo tiró la política por otro
    motivo y `cupo` si pasó la política y quedó fuera del comentario. El detalle
    dice el nodo y el hallazgo (`found_by`). Sin `kept` ni `shown`, como antes.
    """
    matched_set = set(matched)
    trap_set = set(traps)
    declined_set = set(declined)
    refuted_set = set(refuted)
    owners = found_by or {}
    rows: list[dict[str, str]] = []
    for label in labels:
        label_id = str(label.get("id") or "")
        kind = str(label.get("kind") or "")
        if kind == "must_not":
            if label_id in trap_set:
                rows.append({"id": label_id, "cause": "trampa", "detail": ""})
            continue
        if kind != "expected":
            continue
        if label_id in matched_set:
            cause, node = _lost_after_merge(label_id, kept=kept, shown=shown, refuted=refuted_set)
            finding = owners.get(label_id, "")
            detail = f"{node}: {finding}" if node and finding else node
            rows.append({"id": label_id, "cause": cause, "detail": detail})
            continue
        cause, detail = _cause(
            label,
            unmatched=unmatched,
            skipped=skipped,
            declined=declined_set,
            roster=roster,
            tools=tools,
        )
        rows.append({"id": label_id, "cause": cause, "detail": detail})
    return rows


def _lost_after_merge(
    label_id: str,
    *,
    kept: Sequence[str] | None,
    shown: Sequence[str] | None,
    refuted: set[str],
) -> tuple[str, str]:
    """La causa y el nodo de una etiqueta que `merged` casa (088 AF9)."""
    if kept is not None and label_id not in kept:
        if label_id in refuted:
            return "verificador", "verify"
        return "politica", "policy"
    if shown is not None and label_id not in shown:
        return "cupo", "publish"
    return "acierto", ""


def _cause(
    label: Mapping[str, object],
    *,
    unmatched: Sequence[Mapping[str, object]],
    skipped: Mapping[str, str],
    declined: set[str],
    roster: Mapping[str, str] | None,
    tools: bool,
) -> tuple[str, str]:
    difficulty = str(label.get("difficulty") or "")
    if difficulty in _INVISIBLE and not tools:
        return "invisible", difficulty
    file = label.get("file")
    if isinstance(file, str) and file in skipped:
        return "lote", skipped[file]
    subset = str(label.get("subset") or "")
    if subset and subset in declined:
        return "puerta", subset
    if roster is not None and subset and subset not in roster:
        return "roster", subset
    if _anchored(label, unmatched):
        return "ancla", ""
    return "revisor", ""


def _anchored(label: Mapping[str, object], unmatched: Sequence[Mapping[str, object]]) -> bool:
    """¿Algún hallazgo sin atribuir cuenta este defecto, pero en otro sitio?

    En el mismo fichero basta un fragmento. En otro hacen falta dos, o el único que
    declare la etiqueta: los fragmentos dicen el defecto con palabras (092 D5) y una
    sola la puede compartir un apunte sobre otra cosa.
    """
    fragments = label.get("match")
    if not isinstance(fragments, Sequence) or isinstance(fragments, str):
        return False
    wanted = [normalize(str(fragment)) for fragment in fragments if str(fragment)]
    if not wanted:
        return False
    label_file = label.get("file")
    label_line = label.get("line")
    for finding in unmatched:
        text = normalize(str(finding.get("text") or ""))
        same_file = finding.get("file") == label_file
        needed = 1 if same_file else min(2, len(wanted))
        if sum(fragment in text for fragment in wanted) < needed:
            continue
        line = finding.get("line")
        same_line = (
            isinstance(line, int)
            and isinstance(label_line, int)
            and abs(line - label_line) <= _LINE
        )
        if not (same_file and same_line):
            return True
    return False


def conclude(command: str, cells: Sequence[Cell]) -> str:
    """La palabra de la corrida. Una muestra no se convierte en mejora."""
    if command == "launch":
        return "muestra"
    measured = [cell for cell in cells if cell.report is not None]
    broken = [
        cell
        for cell in cells
        if cell.report is None and not cell.invalid.startswith("sin grabación")
    ]
    if not measured or broken:
        return "invalida"
    if command == "banco":
        verdicts = [
            cell.verdict
            for cell in cells
            if cell.config_name != "fabrica"
            and cell.verdict in {"mejora", "empeora", "no concluyente"}
        ]
        if "empeora" in verdicts:
            return "empeora"
        if "mejora" in verdicts:
            return "mejora"
        if verdicts:
            return "no concluyente"
    if any(cell.gates for cell in measured):
        return "compuertas"
    return "base"


@dataclass
class Cell:
    case_name: str
    config_name: str
    review_key: str = ""
    status: str = "abierta"
    report: dict[str, Any] | None = None
    gates: list[dict[str, str]] = field(default_factory=list)
    verdict: str = ""
    # Por qué el veredicto no compara: dos criterios de cuenta distintos (092 D6).
    reason: str = ""
    invalid: str = ""
    groups: int | None = None
    path: str = ""
    attribution: list[dict[str, str]] = field(default_factory=list)
    trace: dict[str, object] | None = None

    def public(self) -> dict[str, object]:
        return {
            "case": self.case_name,
            "config": self.config_name,
            "review_key": self.review_key,
            "status": self.status,
            "report": self.report,
            "gates": list(self.gates),
            "verdict": self.verdict,
            "reason": self.reason,
            "invalid": self.invalid,
            "groups": self.groups,
            "path": self.path,
            "attribution": list(self.attribution),
            "trace": self.trace,
        }


@dataclass
class Run:
    id: str
    created_at: datetime
    mode: str
    origin: str
    command: str
    config: dict[str, Any]
    codigo: str = ""
    commit: str = ""
    guide_hash: str = ""
    status: str = "abierta"
    closed_at: datetime | None = None
    graph_shape: dict[str, Any] | None = None
    dial_snapshot: dict[str, Any] | None = None
    conclusion: str = ""
    frozen: bool = False
    cells: list[Cell] = field(default_factory=list)

    def summary(self, cases: Sequence[str] | None = None) -> dict[str, object]:
        """El resumen de la lista. `cases` evita cargar las celdas (086 D6)."""
        names = sorted({cell.case_name for cell in self.cells}) if cases is None else list(cases)
        return {
            "id": self.id,
            "created_at": _stamp(self.created_at),
            "closed_at": _stamp(self.closed_at),
            "mode": self.mode,
            "origin": self.origin,
            "command": self.command,
            "status": self.status,
            "conclusion": self.conclusion,
            "codigo": self.codigo,
            "commit": self.commit,
            "config": self.config.get("name", ""),
            # `candidata:<id>` si midió una grabación provisional.
            "recording": str(self.config.get("recording") or VERSIONADA),
            "cases": names,
        }

    def public(self) -> dict[str, object]:
        body = self.summary()
        body.update(
            {
                "guide_hash": self.guide_hash,
                "graph_shape": self.graph_shape,
                "dial_snapshot": self.dial_snapshot,
                "config_document": self.config,
                "cells": [cell.public() for cell in self.cells],
                # Lo de cada rol sumando los casos medidos (088 AF8). Una
                # corrida anterior no trae `by_role` en sus celdas: vacío.
                "by_role": aggregate_by_role(
                    cell.report.get("by_role")
                    for cell in self.cells
                    if cell.report is not None and not cell.invalid
                ),
            }
        )
        return body


def aggregate_by_role(
    entries: Iterable[Mapping[str, Mapping[str, Any]] | None],
) -> dict[str, dict[str, Any]]:
    """El informe por rol de una corrida: la suma de sus casos (088 AF8).

    Cada entrada es el `by_role` del informe de un caso. Solo cuentan para recall
    y precision los casos en que el rol tiene etiquetas. Con menos de
    `MIN_ROLE_LABELS` etiquetas en total, `sample` es `insuficiente` y el número
    no sostiene un veredicto.
    """
    out: dict[str, dict[str, Any]] = {}
    for by_role in entries:
        for role, entry in (by_role or {}).items():
            total = out.setdefault(role, {"labels": 0, "calls": 0, "tokens": 0, "cases": 0})
            total["labels"] += int(entry.get("labels") or 0)
            total["calls"] += int(entry.get("calls") or 0)
            total["tokens"] += int(entry.get("tokens") or 0)
            total["cases"] += 1
            for name in MOMENTS:
                point = entry.get(name)
                if not isinstance(point, Mapping):
                    continue
                sums = total.setdefault(
                    name,
                    {
                        "findings": 0,
                        "tp": 0,
                        "tp_any": 0,
                        "fp": 0,
                        "fp_labeled": 0,
                        "repeated": 0,
                    },
                )
                sums["findings"] += int(point.get("findings") or 0)
                sums["fp_labeled"] += int(point.get("fp_labeled") or 0)
                # Un informe anterior a la 092 no contaba repetidos: la suma es
                # «no medido», no 0.
                if point.get("repeated") is None or sums["repeated"] is None:
                    sums["repeated"] = None
                else:
                    sums["repeated"] += int(point["repeated"])
                if entry.get("scored"):
                    sums["tp"] += int(point.get("tp") or 0)
                    sums["tp_any"] += int(point.get("tp_any") or 0)
                    sums["fp"] += int(point.get("fp") or 0)
    for total in out.values():
        labels = total["labels"]
        total["sample"] = (
            "sin etiquetas" if labels == 0 else "insuficiente" if labels < MIN_ROLE_LABELS else "ok"
        )
        for name in MOMENTS:
            sums = total.get(name)
            if not isinstance(sums, dict):
                continue
            sums["recall"] = _ratio(sums["tp"], labels) if labels else None
            sums["precision"] = (
                _ratio(sums["tp_any"], sums["tp_any"] + sums["fp"]) if labels else None
            )
    return dict(sorted(out.items()))


def _ratio(numerator: int, denominator: int) -> float | None:
    if denominator == 0:
        return None
    return round(numerator / denominator, 4)


def _stamp(moment: datetime | None) -> str | None:
    if moment is None:
        return None
    return moment.astimezone(UTC).isoformat()


@runtime_checkable
class EvalRunStore(Protocol):
    def open_run(
        self,
        *,
        mode: str,
        origin: str,
        command: str,
        config: Mapping[str, Any],
        guide_hash: str,
        cells: Sequence[tuple[str, str, str]],
        codigo: str = "",
        commit: str = "",
        frozen: bool = False,
    ) -> str: ...

    def get(self, run_id: str) -> Run | None: ...

    def list_runs(self) -> list[dict[str, object]]: ...

    def freeze(
        self,
        run_id: str,
        *,
        config: Mapping[str, Any],
        guide_hash: str,
        codigo: str,
        commit: str,
    ) -> None: ...

    def close_cell(
        self,
        run_id: str,
        *,
        case_name: str,
        config_name: str,
        review_key: str = "",
        report: Mapping[str, Any] | None = None,
        gates: Sequence[Mapping[str, str]] = (),
        verdict: str = "",
        reason: str = "",
        invalid: str = "",
        groups: int | None = None,
        path: str = "",
        attribution: Sequence[Mapping[str, str]] = (),
        trace: Mapping[str, object] | None = None,
        graph_shape: Mapping[str, Any] | None = None,
        dial_snapshot: Mapping[str, Any] | None = None,
    ) -> None: ...

    def latest_guardia_report(self, case_name: str) -> dict[str, Any] | None:
        """El último *replay* del grafo de producción de un caso (`BASELINE_CELL`)."""
        ...

    def discard(self, run_id: str) -> None: ...


class MemoryEvalRunStore:
    def __init__(self) -> None:
        self._runs: dict[str, Run] = {}

    def open_run(
        self,
        *,
        mode: str,
        origin: str,
        command: str,
        config: Mapping[str, Any],
        guide_hash: str,
        cells: Sequence[tuple[str, str, str]],
        codigo: str = "",
        commit: str = "",
        frozen: bool = False,
    ) -> str:
        run_id = "ev-" + secrets.token_hex(4)
        run = Run(
            id=run_id,
            created_at=datetime.now(UTC),
            mode=mode,
            origin=origin,
            command=command,
            config=dict(config),
            codigo=codigo,
            commit=commit,
            guide_hash=guide_hash,
            frozen=frozen,
            cells=[
                Cell(case_name=case, config_name=name, review_key=key) for case, name, key in cells
            ],
        )
        self._runs[run_id] = run
        self._prune()
        return run_id

    def get(self, run_id: str) -> Run | None:
        return self._runs.get(run_id)

    def list_runs(self) -> list[dict[str, object]]:
        runs = sorted(self._runs.values(), key=lambda run: run.created_at, reverse=True)
        return [run.summary() for run in runs]

    def freeze(
        self,
        run_id: str,
        *,
        config: Mapping[str, Any],
        guide_hash: str,
        codigo: str,
        commit: str,
    ) -> None:
        run = self._runs.get(run_id)
        if run is None or run.frozen:
            return
        run.config = dict(config)
        run.guide_hash = guide_hash
        run.codigo = codigo
        run.commit = commit
        run.frozen = True

    def close_cell(
        self,
        run_id: str,
        *,
        case_name: str,
        config_name: str,
        review_key: str = "",
        report: Mapping[str, Any] | None = None,
        gates: Sequence[Mapping[str, str]] = (),
        verdict: str = "",
        reason: str = "",
        invalid: str = "",
        groups: int | None = None,
        path: str = "",
        attribution: Sequence[Mapping[str, str]] = (),
        trace: Mapping[str, object] | None = None,
        graph_shape: Mapping[str, Any] | None = None,
        dial_snapshot: Mapping[str, Any] | None = None,
    ) -> None:
        run = self._runs.get(run_id)
        if run is None:
            return
        cell = _find_cell(run, case_name=case_name, config_name=config_name, review_key=review_key)
        if cell is None or cell.status == "cerrada":
            return
        _fill_cell(
            cell,
            report=report,
            gates=gates,
            verdict=verdict,
            reason=reason,
            invalid=invalid,
            groups=groups,
            path=path,
            attribution=attribution,
            trace=trace,
        )
        _photo(run, graph_shape=graph_shape, dial_snapshot=dial_snapshot)
        if all(item.status == "cerrada" for item in run.cells):
            run.status = "cerrada"
            run.closed_at = datetime.now(UTC)
            run.conclusion = conclude(run.command, run.cells)
            self._prune()

    def latest_guardia_report(self, case_name: str) -> dict[str, Any] | None:
        runs = sorted(
            (
                run
                for run in self._runs.values()
                if run.command == "eval"
                and run.mode == "replay"
                and run.status == "cerrada"
                and run.conclusion != "invalida"
                and str(run.config.get("recording") or VERSIONADA) == VERSIONADA
            ),
            key=lambda run: run.closed_at or run.created_at,
            reverse=True,
        )
        for run in runs:
            for cell in run.cells:
                if (
                    cell.case_name == case_name
                    and cell.config_name == BASELINE_CELL
                    and cell.report
                ):
                    return dict(cell.report)
        return None

    def discard(self, run_id: str) -> None:
        self._runs.pop(run_id, None)

    def _prune(self) -> None:
        closed = sorted(
            (run for run in self._runs.values() if run.status == "cerrada"),
            key=lambda run: run.created_at,
        )
        extra = len(closed) - RUN_CAP
        if extra <= 0:
            return
        for run in closed[:extra]:
            del self._runs[run.id]


def _find_cell(run: Run, *, case_name: str, config_name: str, review_key: str) -> Cell | None:
    if review_key:
        for cell in run.cells:
            if cell.review_key == review_key:
                return cell
    for cell in run.cells:
        if cell.case_name == case_name and cell.config_name == config_name:
            return cell
    return None


def _fill_cell(
    cell: Cell,
    *,
    report: Mapping[str, Any] | None,
    gates: Sequence[Mapping[str, str]],
    verdict: str,
    reason: str,
    invalid: str,
    groups: int | None,
    path: str,
    attribution: Sequence[Mapping[str, str]],
    trace: Mapping[str, object] | None,
) -> None:
    cell.status = "cerrada"
    cell.report = dict(report) if report is not None else None
    cell.gates = [dict(item) for item in gates]
    cell.verdict = verdict
    cell.reason = reason
    cell.invalid = invalid
    cell.groups = groups
    cell.path = path
    cell.attribution = [dict(item) for item in attribution]
    cell.trace = clip_trace(trace)


def _photo(
    run: Run,
    *,
    graph_shape: Mapping[str, Any] | None,
    dial_snapshot: Mapping[str, Any] | None,
) -> None:
    if run.graph_shape is None and graph_shape is not None:
        run.graph_shape = dict(graph_shape)
    if run.dial_snapshot is None and dial_snapshot is not None:
        run.dial_snapshot = dict(dial_snapshot)


class PostgresEvalRunStore:
    """Tablas `eval_runs` y `eval_run_cases` (migraciones 23 y 30)."""

    def __init__(self, database_url: str, *, timeout: int = 2) -> None:
        self._url = database_url
        self._timeout = timeout

    def ping(self) -> None:
        with self._connect() as conn:
            conn.execute("SELECT 1")

    def open_run(
        self,
        *,
        mode: str,
        origin: str,
        command: str,
        config: Mapping[str, Any],
        guide_hash: str,
        cells: Sequence[tuple[str, str, str]],
        codigo: str = "",
        commit: str = "",
        frozen: bool = False,
    ) -> str:
        run_id = "ev-" + secrets.token_hex(4)
        try:
            with self._connect() as conn, conn.transaction():
                conn.execute(
                    "INSERT INTO eval_runs "
                    "(id, mode, origin, command, status, config, codigo, commit, "
                    "guide_hash, frozen) "
                    "VALUES (%s, %s, %s, %s, 'abierta', %s::jsonb, %s, %s, %s, %s)",
                    (
                        run_id,
                        mode,
                        origin,
                        command,
                        _dump(dict(config)),
                        codigo,
                        commit,
                        guide_hash,
                        frozen,
                    ),
                )
                for case_name, config_name, review_key in cells:
                    conn.execute(
                        "INSERT INTO eval_run_cases "
                        "(run_id, case_name, config_name, review_key, status) "
                        "VALUES (%s, %s, %s, %s, 'abierta')",
                        (run_id, case_name, config_name, review_key),
                    )
                self._prune_conn(conn)
        except EvalRunUnavailable:
            raise
        except Exception as exc:
            raise EvalRunUnavailable(str(exc)) from exc
        return run_id

    def get(self, run_id: str) -> Run | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM eval_runs WHERE id = %s", (run_id,)).fetchone()
            if row is None:
                return None
            cases = conn.execute(
                "SELECT * FROM eval_run_cases WHERE run_id = %s ORDER BY case_name, config_name",
                (run_id,),
            ).fetchall()
        return _run_from_row(row, cases)

    def list_runs(self) -> list[dict[str, object]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM eval_runs ORDER BY created_at DESC LIMIT %s",
                (RUN_CAP,),
            ).fetchall()
            ids = [str(row["id"]) for row in rows]
            names = conn.execute(
                "SELECT run_id, array_agg(DISTINCT case_name ORDER BY case_name) AS cases "
                "FROM eval_run_cases WHERE run_id = ANY(%s) GROUP BY run_id",
                (ids,),
            ).fetchall()
        cases = {str(item["run_id"]): list(item["cases"] or []) for item in names}
        return [_run_from_row(row, ()).summary(cases.get(str(row["id"]), [])) for row in rows]

    def freeze(
        self,
        run_id: str,
        *,
        config: Mapping[str, Any],
        guide_hash: str,
        codigo: str,
        commit: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE eval_runs SET config = %s::jsonb, guide_hash = %s, "
                "codigo = %s, commit = %s, frozen = true "
                "WHERE id = %s AND frozen = false",
                (_dump(dict(config)), guide_hash, codigo, commit, run_id),
            )

    def close_cell(
        self,
        run_id: str,
        *,
        case_name: str,
        config_name: str,
        review_key: str = "",
        report: Mapping[str, Any] | None = None,
        gates: Sequence[Mapping[str, str]] = (),
        verdict: str = "",
        reason: str = "",
        invalid: str = "",
        groups: int | None = None,
        path: str = "",
        attribution: Sequence[Mapping[str, str]] = (),
        trace: Mapping[str, object] | None = None,
        graph_shape: Mapping[str, Any] | None = None,
        dial_snapshot: Mapping[str, Any] | None = None,
    ) -> None:
        stored = clip_trace(trace)
        with self._connect() as conn, conn.transaction():
            conn.execute("SELECT id FROM eval_runs WHERE id = %s FOR UPDATE", (run_id,))
            if review_key:
                updated = conn.execute(
                    "UPDATE eval_run_cases SET status = 'cerrada', report = %s::jsonb, "
                    "gates = %s::jsonb, verdict = %s, reason = %s, invalid = %s, groups = %s, "
                    "path = %s, attribution = %s::jsonb, trace = %s::jsonb "
                    "WHERE run_id = %s AND review_key = %s AND status = 'abierta'",
                    (
                        _dump(dict(report) if report is not None else None),
                        _dump(list(gates)),
                        verdict,
                        reason,
                        invalid,
                        groups,
                        path,
                        _dump(list(attribution)),
                        _dump(stored),
                        run_id,
                        review_key,
                    ),
                )
            else:
                updated = conn.execute(
                    "UPDATE eval_run_cases SET status = 'cerrada', report = %s::jsonb, "
                    "gates = %s::jsonb, verdict = %s, reason = %s, invalid = %s, groups = %s, "
                    "path = %s, attribution = %s::jsonb, trace = %s::jsonb "
                    "WHERE run_id = %s AND case_name = %s AND config_name = %s "
                    "AND status = 'abierta'",
                    (
                        _dump(dict(report) if report is not None else None),
                        _dump(list(gates)),
                        verdict,
                        reason,
                        invalid,
                        groups,
                        path,
                        _dump(list(attribution)),
                        _dump(stored),
                        run_id,
                        case_name,
                        config_name,
                    ),
                )
            if updated.rowcount == 0:
                return
            if graph_shape is not None:
                conn.execute(
                    "UPDATE eval_runs SET graph_shape = %s::jsonb "
                    "WHERE id = %s AND graph_shape IS NULL",
                    (_dump(dict(graph_shape)), run_id),
                )
            if dial_snapshot is not None:
                conn.execute(
                    "UPDATE eval_runs SET dial_snapshot = %s::jsonb "
                    "WHERE id = %s AND dial_snapshot IS NULL",
                    (_dump(dict(dial_snapshot)), run_id),
                )
            pending = conn.execute(
                "SELECT count(*) AS n FROM eval_run_cases WHERE run_id = %s AND status = 'abierta'",
                (run_id,),
            ).fetchone()
            if pending is not None and int(pending["n"]) == 0:
                run = self._load_locked(conn, run_id)
                if run is not None and run.status != "cerrada":
                    conn.execute(
                        "UPDATE eval_runs SET status = 'cerrada', closed_at = now(), "
                        "conclusion = %s WHERE id = %s AND status = 'abierta'",
                        (conclude(run.command, run.cells), run_id),
                    )
                    self._prune_conn(conn)

    def latest_guardia_report(self, case_name: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT c.report FROM eval_run_cases c "
                "JOIN eval_runs r ON r.id = c.run_id "
                "WHERE r.command = 'eval' AND r.mode = 'replay' AND r.status = 'cerrada' "
                "AND r.conclusion <> 'invalida' AND c.case_name = %s "
                "AND coalesce(r.config->>'recording', 'versionada') = 'versionada' "
                "AND c.config_name = %s AND c.report IS NOT NULL "
                "ORDER BY r.closed_at DESC NULLS LAST LIMIT 1",
                (case_name, BASELINE_CELL),
            ).fetchone()
        if row is None:
            return None
        report = _load_json(row["report"])
        return report if isinstance(report, dict) else None

    def discard(self, run_id: str) -> None:
        try:
            with self._connect() as conn:
                conn.execute("DELETE FROM eval_runs WHERE id = %s", (run_id,))
        except EvalRunUnavailable:
            raise
        except Exception as exc:
            raise EvalRunUnavailable(str(exc)) from exc

    def _load_locked(self, conn: Any, run_id: str) -> Run | None:
        row = conn.execute("SELECT * FROM eval_runs WHERE id = %s", (run_id,)).fetchone()
        if row is None:
            return None
        cases = conn.execute(
            "SELECT * FROM eval_run_cases WHERE run_id = %s",
            (run_id,),
        ).fetchall()
        return _run_from_row(row, cases)

    def _prune_conn(self, conn: Any) -> None:
        conn.execute(
            "DELETE FROM eval_runs WHERE id IN ("
            "SELECT id FROM eval_runs WHERE status = 'cerrada' "
            "ORDER BY created_at DESC OFFSET %s)",
            (RUN_CAP,),
        )

    def _connect(self) -> Any:
        import psycopg
        from psycopg.rows import dict_row

        try:
            return psycopg.connect(
                self._url,
                autocommit=True,
                row_factory=dict_row,
                connect_timeout=self._timeout,
                options="-c statement_timeout=10000",
            )
        except Exception as exc:
            raise EvalRunUnavailable(str(exc)) from exc


def try_store(database_url: str, *, timeout: int = 1) -> PostgresEvalRunStore | None:
    """El almacén si la base responde. Si no, None: la medida sigue en la consola."""
    url = database_url.strip()
    if not url:
        return None
    store = PostgresEvalRunStore(url, timeout=timeout)
    try:
        store.ping()
    except EvalRunUnavailable:
        return None
    return store


def _dump(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _load_json(value: object) -> object:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except json.JSONDecodeError:
            return None
    return value


def _run_from_row(row: Mapping[str, Any], cases: Sequence[Mapping[str, Any]]) -> Run:
    config = _load_json(row["config"])
    shape = _load_json(row["graph_shape"])
    dials = _load_json(row["dial_snapshot"])
    return Run(
        id=str(row["id"]),
        created_at=row["created_at"],
        closed_at=row["closed_at"],
        mode=str(row["mode"]),
        origin=str(row["origin"]),
        command=str(row["command"]),
        status=str(row["status"]),
        config=config if isinstance(config, dict) else {},
        codigo=str(row["codigo"] or ""),
        commit=str(row["commit"] or ""),
        guide_hash=str(row["guide_hash"] or ""),
        graph_shape=shape if isinstance(shape, dict) else None,
        dial_snapshot=dials if isinstance(dials, dict) else None,
        conclusion=str(row["conclusion"] or ""),
        frozen=bool(row["frozen"]),
        cells=[_cell_from_row(item) for item in cases],
    )


def _cell_from_row(row: Mapping[str, Any]) -> Cell:
    report = _load_json(row["report"])
    gates = _load_json(row["gates"])
    attribution = _load_json(row["attribution"])
    trace = _load_json(row["trace"])
    groups = row["groups"]
    return Cell(
        case_name=str(row["case_name"]),
        config_name=str(row["config_name"]),
        review_key=str(row["review_key"] or ""),
        status=str(row["status"]),
        report=report if isinstance(report, dict) else None,
        gates=list(gates) if isinstance(gates, list) else [],
        verdict=str(row["verdict"] or ""),
        reason=str(row["reason"] or ""),
        invalid=str(row["invalid"] or ""),
        groups=int(groups) if isinstance(groups, int) else None,
        path=str(row["path"] or ""),
        attribution=list(attribution) if isinstance(attribution, list) else [],
        trace=trace if isinstance(trace, dict) else None,
    )
