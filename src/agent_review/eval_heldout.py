"""Casos apartados del gold set (088 D7 y D11).

Un caso apartado es un caso del gold set que el analista no ve. No vive en el
repositorio: se guarda entero en Postgres (`eval_heldout_cases`), con su
versión, y solo lo leen dos procesos: la medida de los apartados dentro del
`eval-worker` y el `juez` del analista (090). Los dos devuelven cifras agregadas y
el veredicto.

La frontera está en la forma del almacén:

- `add` guarda un caso que una persona carga con `make eval-apartar`.
- `list` da solo nombre, versión, número de ficheros, tamaño y fechas. Nunca
  etiquetas, diff ni código: es lo único que puede llegar a una consola.
- `materialize` escribe la última versión de cada caso en un directorio
  temporal fuera del repo, para que el harness la cargue. Es la puerta de la
  medida y no devuelve el contenido: devuelve rutas.

No hay ningún método que devuelva el contenido de un caso a quien lo llama, y
ni la API del escritorio ni el CLI abren este almacén para leer. Un caso
apartado nunca se escribe en el repo: `read_case_dir` rechaza un directorio
dentro de él y `materialize` rechaza un destino dentro de él.
"""

from __future__ import annotations

import base64
import builtins
import contextlib
import io
import json
import logging
import re
import shutil
import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, Protocol, runtime_checkable

from agent_review.goldset import _goldset_candidates, goldset_root

# Un caso del gold set ocupa hoy entre 36 KB y 240 KB. Uno de más de 8 MB trae
# algo que no es un caso (un `node_modules`, un binario).
MAX_CASE_BYTES = 8 * 1024 * 1024

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
# Ficheros que no son del caso aunque estén en su directorio.
_SKIPPED_DIRS = frozenset({".git", "__pycache__"})


class HeldoutRefused(Exception):
    """El caso no se aparta, o no se puede materializar, por un motivo claro."""


class HeldoutUnavailable(Exception):
    """La base no responde. Un caso apartado no se pierde en silencio."""


@dataclass(frozen=True)
class HeldoutSummary:
    """Lo único de un caso apartado que puede verse fuera de quien lo mide."""

    name: str
    version: int
    files: int
    bytes: int
    loaded_at: datetime
    first_loaded_at: datetime

    def to_dict(self) -> dict[str, object]:
        return {
            "name": self.name,
            "version": self.version,
            "files": self.files,
            "bytes": self.bytes,
            "loaded_at": _stamp(self.loaded_at),
            "first_loaded_at": _stamp(self.first_loaded_at),
        }


@dataclass(frozen=True)
class MaterializedCase:
    """Un caso escrito en el directorio temporal de la medida."""

    name: str
    version: int
    case_fingerprint: str
    path: Path


@dataclass(frozen=True)
class CaseContent:
    """Un caso leído de su directorio, listo para guardarse.

    `files` va de ruta relativa (POSIX) a `{"encoding": "utf-8" | "base64",
    "data": ...}`. Es lo que se guarda en `content`.
    """

    name: str
    case_fingerprint: str
    files: Mapping[str, Mapping[str, str]]

    @property
    def size(self) -> int:
        return sum(_file_bytes(item) for item in self.files.values())

    def as_json(self) -> dict[str, Any]:
        return {"files": {path: dict(item) for path, item in sorted(self.files.items())}}


def _stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat()


def _file_bytes(item: Mapping[str, str]) -> int:
    data = item.get("data", "")
    if item.get("encoding") == "base64":
        return len(base64.b64decode(data))
    return len(data.encode("utf-8"))


def _repo_roots() -> tuple[Path, ...]:
    """El repo en desarrollo y la copia de la imagen (`/app`)."""
    return tuple(dict.fromkeys(candidate.parents[2] for candidate in _goldset_candidates()))


def _inside(path: Path, roots: Sequence[Path]) -> Path | None:
    resolved = path.resolve()
    for root in roots:
        try:
            resolved.relative_to(root.resolve())
        except ValueError:
            continue
        return root
    return None


def read_case_dir(
    directory: str | Path,
    *,
    repo_roots: Sequence[Path] | None = None,
    gold_root: Path | None = None,
) -> CaseContent:
    """Lee y valida un caso para apartarlo. Lo que falla, sale `HeldoutRefused`.

    Rechaza un directorio dentro del repo (incluido el gold set): un caso que
    estuvo en el repo está en su historial y el analista puede verlo (D11). Lo
    valida con `harness.load_case`, como un caso del gold set, y rechaza uno que
    se llama como un caso del gold set o trae el mismo `diff.patch`.
    """
    base = Path(directory)
    if not base.is_dir():
        raise HeldoutRefused(f"no existe el directorio {base}")
    roots = tuple(repo_roots) if repo_roots is not None else _repo_roots()
    gold = gold_root if gold_root is not None else goldset_root()
    inside = _inside(base, (gold, *roots))
    if inside is not None:
        raise HeldoutRefused(
            f"{base} está dentro del repo ({inside}): un caso apartado nunca entra en él"
        )
    case = _load_with_harness(base)
    name = _require_name(str(case.name))
    _refuse_seen_case(name, case.diff, gold)
    files = _read_files(base)
    content = CaseContent(name=name, case_fingerprint=_fingerprint(case), files=files)
    if content.size > MAX_CASE_BYTES:
        raise HeldoutRefused(
            f"el caso ocupa {content.size} bytes y el tope es {MAX_CASE_BYTES}: "
            "deja solo labels.yaml, diff.patch, fixtures/ y sus grabaciones"
        )
    return content


def _load_with_harness(base: Path) -> Any:
    from agent_review.eval_jobs import EvalRefused, load_modules

    try:
        harness, _banco = load_modules()
    except EvalRefused as exc:
        raise HeldoutRefused(str(exc)) from exc
    try:
        return harness.load_case(base)
    except FileNotFoundError as exc:
        raise HeldoutRefused(f"al caso le falta {Path(exc.filename or '').name}") from exc
    except (KeyError, ValueError, TypeError) as exc:
        raise HeldoutRefused(f"el caso no carga con el harness: {exc}") from exc


def _fingerprint(case: Any) -> str:
    from agent_review.eval_jobs import load_modules

    harness, _banco = load_modules()
    return str(harness.case_fingerprint(case))


def _require_name(name: str) -> str:
    if not _NAME.fullmatch(name):
        raise HeldoutRefused(
            f"el caso se llama {name!r}: el nombre va con letras, cifras, «-» o «_», "
            "hasta 64 caracteres"
        )
    return name


def _refuse_seen_case(name: str, diff: str, gold: Path) -> None:
    if (gold / name).exists():
        raise HeldoutRefused(
            f"ya hay un caso {name} en el gold set: un apartado es un caso nuevo, "
            "que nunca estuvo en el repo"
        )
    if not gold.is_dir():
        return
    for patch in sorted(gold.glob("*/diff.patch")):
        if patch.read_text(encoding="utf-8") == diff:
            raise HeldoutRefused(
                f"el diff.patch es el del caso {patch.parent.name} del gold set: "
                "un apartado es un caso nuevo, que nunca estuvo en el repo"
            )


def _read_files(base: Path) -> dict[str, dict[str, str]]:
    files: dict[str, dict[str, str]] = {}
    for path in sorted(base.rglob("*")):
        relative = path.relative_to(base)
        if _SKIPPED_DIRS.intersection(relative.parts):
            continue
        if path.is_symlink():
            raise HeldoutRefused(
                f"{relative.as_posix()} es un enlace: copia el fichero, el caso se guarda entero"
            )
        if not path.is_file():
            continue
        raw = path.read_bytes()
        try:
            files[relative.as_posix()] = {"encoding": "utf-8", "data": raw.decode("utf-8")}
        except UnicodeDecodeError:
            files[relative.as_posix()] = {
                "encoding": "base64",
                "data": base64.b64encode(raw).decode("ascii"),
            }
    return files


def _write_case(files: Mapping[str, Any], target: Path) -> None:
    for relative, item in files.items():
        pure = PurePosixPath(relative)
        if pure.is_absolute() or ".." in pure.parts:
            raise HeldoutRefused(f"ruta fuera del caso en el contenido guardado: {relative}")
        destination = target.joinpath(*pure.parts)
        destination.parent.mkdir(parents=True, exist_ok=True)
        data = str(item.get("data", ""))
        if item.get("encoding") == "base64":
            destination.write_bytes(base64.b64decode(data))
        else:
            destination.write_text(data, encoding="utf-8")


def _check_target(target: Path, repo_roots: Sequence[Path] | None) -> None:
    roots = tuple(repo_roots) if repo_roots is not None else _repo_roots()
    inside = _inside(target, roots)
    if inside is not None:
        raise HeldoutRefused(
            f"{target} está dentro del repo ({inside}): un caso apartado nunca se escribe en él"
        )
    if target.exists() and any(target.iterdir()):
        raise HeldoutRefused(f"{target} no está vacío: los apartados van a un directorio nuevo")


@runtime_checkable
class HeldoutStore(Protocol):
    def add(self, content: CaseContent) -> int: ...

    def list(self) -> list[HeldoutSummary]: ...

    def materialize(
        self, target: Path, *, repo_roots: Sequence[Path] | None = None
    ) -> builtins.list[MaterializedCase]: ...


@dataclass
class _Row:
    name: str
    version: int
    created_at: datetime
    case_fingerprint: str
    files: int
    bytes: int
    content: dict[str, Any]


class MemoryHeldoutStore:
    """El de los tests."""

    def __init__(self) -> None:
        self._rows: builtins.list[_Row] = []

    def add(self, content: CaseContent) -> int:
        _require_name(content.name)
        version = 1 + max(
            (row.version for row in self._rows if row.name == content.name), default=0
        )
        self._rows.append(
            _Row(
                name=content.name,
                version=version,
                created_at=datetime.now(UTC),
                case_fingerprint=content.case_fingerprint,
                files=len(content.files),
                bytes=content.size,
                content=json.loads(json.dumps(content.as_json())),
            )
        )
        return version

    def list(self) -> list[HeldoutSummary]:
        return [
            HeldoutSummary(
                name=row.name,
                version=row.version,
                files=row.files,
                bytes=row.bytes,
                loaded_at=row.created_at,
                first_loaded_at=min(
                    item.created_at for item in self._rows if item.name == row.name
                ),
            )
            for row in self._latest()
        ]

    def materialize(
        self, target: Path, *, repo_roots: Sequence[Path] | None = None
    ) -> builtins.list[MaterializedCase]:
        _check_target(target, repo_roots)
        found: list[MaterializedCase] = []
        for row in self._latest():
            name = _require_name(row.name)
            path = target / name
            _write_case(row.content.get("files") or {}, path)
            found.append(MaterializedCase(name, row.version, row.case_fingerprint, path))
        return found

    def _latest(self) -> builtins.list[_Row]:
        latest: dict[str, _Row] = {}
        for row in self._rows:
            if row.name not in latest or row.version > latest[row.name].version:
                latest[row.name] = row
        return [latest[name] for name in sorted(latest)]


# Columnas que puede leer `list`: nunca `content`.
_SUMMARY_COLUMNS = "name, version, created_at, files, bytes"


class PostgresHeldoutStore:
    """Tabla `eval_heldout_cases` (migración 29)."""

    def __init__(self, database_url: str, *, timeout: int = 2) -> None:
        self._url = database_url
        self._timeout = timeout

    def ping(self) -> None:
        with self._connect() as conn:
            conn.execute("SELECT 1 FROM eval_heldout_cases LIMIT 1")

    def add(self, content: CaseContent) -> int:
        _require_name(content.name)
        try:
            with self._connect() as conn, conn.transaction():
                # Dos cargas del mismo nombre a la vez no se quedan la misma versión.
                conn.execute(
                    "SELECT pg_advisory_xact_lock(hashtext(%s))",
                    ("eval_heldout_cases:" + content.name,),
                )
                row = conn.execute(
                    "SELECT coalesce(max(version), 0) + 1 AS version "
                    "FROM eval_heldout_cases WHERE name = %s",
                    (content.name,),
                ).fetchone()
                version = int(row["version"])
                conn.execute(
                    "INSERT INTO eval_heldout_cases "
                    "(name, version, case_fingerprint, files, bytes, content) "
                    "VALUES (%s, %s, %s, %s, %s, %s::jsonb)",
                    (
                        content.name,
                        version,
                        content.case_fingerprint,
                        len(content.files),
                        content.size,
                        json.dumps(content.as_json(), ensure_ascii=False),
                    ),
                )
        except HeldoutUnavailable:
            raise
        except Exception as exc:
            raise HeldoutUnavailable(str(exc)) from exc
        return version

    def list(self) -> list[HeldoutSummary]:
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT DISTINCT ON (name) {_SUMMARY_COLUMNS}, "
                "min(created_at) OVER (PARTITION BY name) AS first_loaded_at "
                "FROM eval_heldout_cases ORDER BY name, version DESC"
            ).fetchall()
        return [
            HeldoutSummary(
                name=str(row["name"]),
                version=int(row["version"]),
                files=int(row["files"]),
                bytes=int(row["bytes"]),
                loaded_at=row["created_at"],
                first_loaded_at=row["first_loaded_at"],
            )
            for row in rows
        ]

    def materialize(
        self, target: Path, *, repo_roots: Sequence[Path] | None = None
    ) -> builtins.list[MaterializedCase]:
        _check_target(target, repo_roots)
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT DISTINCT ON (name) name, version, case_fingerprint, content "
                "FROM eval_heldout_cases ORDER BY name, version DESC"
            ).fetchall()
        found: list[MaterializedCase] = []
        for row in rows:
            content = row["content"]
            if isinstance(content, str):
                content = json.loads(content)
            name = _require_name(str(row["name"]))
            path = target / name
            _write_case((content or {}).get("files") or {}, path)
            found.append(
                MaterializedCase(name, int(row["version"]), str(row["case_fingerprint"]), path)
            )
        return found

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
            raise HeldoutUnavailable(str(exc)) from exc


def try_heldout(database_url: str, *, timeout: int = 1) -> PostgresHeldoutStore | None:
    """El almacén si la base responde y la tabla existe. Si no, None."""
    url = database_url.strip()
    if not url:
        return None
    store = PostgresHeldoutStore(url, timeout=timeout)
    try:
        store.ping()
    except Exception:
        return None
    return store


def set_aside(
    directory: str | Path, *, store: HeldoutStore | None = None
) -> tuple[CaseContent, int]:
    """Lee, valida y guarda un caso apartado; devuelve el caso y su versión.

    Es lo que corre `make eval-apartar`. Sin base, `HeldoutRefused`: un caso
    apartado no tiene otro sitio donde guardarse.
    """
    content = read_case_dir(directory)
    if store is None:
        from agent_review.settings import Settings

        store = try_heldout(Settings().database_url)
    if store is None:
        raise HeldoutRefused("los casos apartados viven en Postgres y la base no responde")
    try:
        version = store.add(content)
    except HeldoutUnavailable as exc:
        raise HeldoutRefused(f"la base no guardó el caso: {exc}") from exc
    return content, version


@dataclass
class HeldoutAggregate:
    """Cifras de un grupo de casos. Sin nombres, etiquetas ni hallazgos."""

    cases: int = 0
    measured: int = 0
    invalid: int = 0
    expected: int = 0
    found: int = 0
    traps: int = 0
    published: int = 0
    calls: int = 0
    tokens: int = 0
    failed_gate: int = 0

    def add(self, report: Any, run: Any) -> None:
        self.measured += 1
        counts = getattr(report, "counts", {}) or {}
        self.expected += int(counts.get("tp", 0)) + int(counts.get("fn", 0))
        self.found += int(counts.get("tp", 0))
        self.traps += int(counts.get("fp_labeled", 0))
        self.published += int(counts.get("published", 0))
        by_role = getattr(run, "usage_by_role", None) or {}
        self.calls += sum(int((item or {}).get("calls") or 0) for item in by_role.values())
        self.tokens += int(getattr(run, "tokens", 0) or 0)

    def fail_gate(self) -> None:
        self.failed_gate += 1

    @property
    def recall(self) -> float | None:
        return None if self.expected == 0 else self.found / self.expected

    def line(self, title: str) -> str:
        recall = "—" if self.recall is None else f"{self.recall:.4f}"
        return (
            f"{title}: {self.cases} caso(s), {self.measured} medido(s), "
            f"{self.invalid} no medible(s); recall {recall}; "
            f"encontrados {self.found}/{self.expected}; trampas {self.traps}; "
            f"publicados {self.published}; llamadas {self.calls}; tokens {self.tokens}"
        )


def _worse(left: str, right: str) -> str:
    order = {"aprobada": 0, "controles fallidos": 1, "no medible": 2}
    return left if order.get(left, 2) >= order.get(right, 2) else right


def _verdict_of(group: HeldoutAggregate) -> str:
    if group.cases == 0:
        return "no medible"
    if group.invalid:
        return "no medible"
    if group.failed_gate:
        return "controles fallidos"
    return "aprobada"


def _score_dir(directory: Path) -> tuple[Any, Any]:
    """Replay del grafo de producción sobre un directorio de caso."""
    from agent_review.eval_jobs import GRAPH_RECORDING, graph_settings, load_modules
    from agent_review.models_registry import ModelRegistry

    harness, _banco = load_modules()
    case = harness.load_case(directory)
    recording_path = directory / GRAPH_RECORDING
    if not recording_path.is_file():
        raise harness.IncompleteMeasurement("sin grabación")
    recording = harness.Recording.load(recording_path)
    settings = graph_settings(case)
    models = dict(ModelRegistry.from_settings(settings, gated=False).roles)
    report, run = harness.evaluate_graph_detail(
        case,
        settings=settings,
        models=harness.CaseModels.replay(models, recording, case),
        mode="replay",
        recording=recording,
        config=harness.CONFIG_GRAFO,
    )
    return report, run


@contextmanager
def _silenced() -> Iterator[None]:
    """Nada de lo que corre dentro escribe en la consola ni en el log (088 D11).

    El grafo avisa con rutas, ids y títulos de hallazgos, y Python manda los
    `WARNING` a stderr aunque nadie configure el log. De un caso apartado solo
    salen agregados.
    """
    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        with (
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()),
        ):
            yield
    finally:
        logging.disable(previous)


def _measure_dirs(
    directories: Sequence[Path],
    score: Callable[[Path], tuple[Any, Any]],
) -> HeldoutAggregate:
    from agent_review.eval_jobs import load_modules

    harness, banco = load_modules()
    group = HeldoutAggregate(cases=len(directories))
    for directory in directories:
        try:
            report, run = score(directory)
            case = harness.load_case(directory)
        except Exception:
            group.invalid += 1
            continue
        group.add(report, run)
        # Las mismas compuertas que `make eval STRICT=1`, sin nombrar el caso.
        if banco.gate_hits(case, report):
            group.fail_gate()
    return group


def measure_heldout(
    *,
    store: HeldoutStore | None = None,
    score: Callable[[Path], tuple[Any, Any]] | None = None,
    gold: Path | None = None,
) -> str:
    """Mide vistos y apartados y devuelve solo agregados y el veredicto (AF30, D7).

    Materializa los apartados fuera del repo, corre el grafo en *replay* y no
    imprime nombres, etiquetas, hallazgos ni código. El veredicto es el peor
    de los dos grupos.
    """
    if store is None:
        from agent_review.settings import Settings

        store = try_heldout(Settings().database_url)
    if store is None:
        raise HeldoutRefused("los casos apartados viven en Postgres y la base no responde")
    held = store.list()
    if not held:
        raise HeldoutRefused("no hay casos apartados")
    score = score or _score_dir
    root = Path(tempfile.mkdtemp(prefix="eval-apartados-"))
    try:
        with _silenced():
            materialized = store.materialize(root)
            held_dirs = [item.path for item in materialized]
            held_group = _measure_dirs(held_dirs, score)
        seen_root = gold if gold is not None else goldset_root()
        seen_dirs = sorted(
            path
            for path in seen_root.iterdir()
            if path.is_dir() and (path / "labels.yaml").is_file()
        )
        seen_group = _measure_dirs(seen_dirs, score)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    verdict = _worse(_verdict_of(seen_group), _verdict_of(held_group))
    return "\n".join(
        (
            seen_group.line("vistos"),
            held_group.line("apartados"),
            f"veredicto: {verdict}",
        )
    )
