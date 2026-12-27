"""El maestro: pistas del motor `claude` para hacer crecer el gold set (088 D8).

Compara los hallazgos de dos reviews del mismo PR y del mismo commit, una del
motor `claude` (el maestro) y otra del motor `llm` (el alumno). Cada hallazgo
sin par es una **pista**:

- `no_visto`: el `claude` lo encontró y el `llm` no tiene nada en ese sitio.
- `ruido`: el `llm` lo publicó y el `claude` no tiene nada en ese sitio.

Una pista no es una etiqueta: la confirma una persona, y el analista redacta un
caso sintético con ese patrón (ADR-0066). Aquí no se llama a ningún modelo ni
al VCS: las dos reviews se eligen en el historial (`reviews:history`) y sus
hallazgos se leen del último checkpoint de su hilo.

Dos hallazgos son pareja si están en el mismo fichero y a `BLOCK_MAX_DISTANCE`
líneas o menos, como un bloque del cupo (071 D7), o si dicen el mismo título
(081 D1) en cualquier línea del fichero. El texto no decide si hay pareja,
porque los dos motores redactan distinto, pero ordena las candidatas: con varias
en el mismo sitio, gana la que más se parece y, a igualdad, la más cercana. El
emparejamiento es uno a uno.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Literal, Protocol

from agent_review.domain.history import ReviewSummary
from agent_review.domain.models import PublicationMode
from agent_review.globs import normalize_path
from agent_review.ranking import BLOCK_MAX_DISTANCE, title_key

MAESTRO = "claude"
ALUMNO = "llm"
# Reviews del PR que se leen del historial para elegir la pareja.
HISTORY_WINDOW = 200
# Un título igual solo cuenta con al menos tantas palabras (081 D1).
_TITLE_MIN_WORDS = 3

PistaKind = Literal["no_visto", "ruido"]
# Lee los canales del último checkpoint de un hilo, o `None` si no está.
ValuesReader = Callable[[str], Mapping[str, Any] | None]


class MaestroError(Exception):
    """Falta una de las dos reviews, no son del mismo commit o no se pueden leer."""


class HistoryReader(Protocol):
    def recent(
        self, *, limit: int = 100, repo: str | None = None, pr_id: int | None = None
    ) -> list[ReviewSummary]: ...


@dataclass(frozen=True)
class Vista:
    """Lo que el maestro necesita de un hallazgo para emparejarlo y enseñarlo."""

    id: str
    file: str
    line: int
    severity: str
    title: str
    why: str = ""

    @classmethod
    def of(cls, finding: Any) -> Vista:
        """De un `Finding` o de su diccionario, tal como lo guarda el checkpoint."""

        def get(name: str, default: Any = "") -> Any:
            if isinstance(finding, Mapping):
                return finding.get(name, default)
            return getattr(finding, name, default)

        severity = get("severity")
        return cls(
            id=str(get("id")),
            file=normalize_path(str(get("file"))),
            line=int(get("line", 0) or 0),
            severity=str(getattr(severity, "value", severity)),
            title=str(get("title")),
            why=str(get("why_it_matters") or ""),
        )


@dataclass(frozen=True)
class Pareja:
    claude: Vista
    llm: Vista
    distancia: int
    parecido: float


@dataclass(frozen=True)
class Pista:
    tipo: PistaKind
    hallazgo: Vista


@dataclass(frozen=True)
class Lado:
    """Una de las dos reviews comparadas."""

    review_key: str
    finished_at: str
    hallazgos: int


@dataclass(frozen=True)
class Comparacion:
    repo: str
    pr_id: int
    head_sha: str
    claude: Lado
    llm: Lado
    parejas: tuple[Pareja, ...] = ()
    pistas: tuple[Pista, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


# --- Elegir las dos reviews ---------------------------------------------------


def elegir(
    summaries: Sequence[ReviewSummary],
    *,
    repo: str,
    pr_id: int,
    commit: str = "",
    claude_key: str = "",
    llm_key: str = "",
) -> tuple[ReviewSummary, ReviewSummary]:
    """La review `claude` y la `llm` del mismo commit, las más recientes.

    `commit` acepta un prefijo del SHA. `claude_key` y `llm_key` fijan una
    ejecución concreta del historial. Sin `commit`, manda la `claude` más
    reciente que tenga una `llm` del mismo commit.
    """
    where = f"{repo}#{pr_id}" + (f" en el commit {commit}" if commit else "")
    pool = [s for s in summaries if s.repo == repo and s.pr_id == pr_id]
    if commit:
        pool = [s for s in pool if s.head_sha.startswith(commit)]
    teachers = _of_engine(pool, MAESTRO, claude_key, where)
    students = _of_engine(pool, ALUMNO, llm_key, where)
    for teacher in teachers:
        for student in students:
            if student.head_sha == teacher.head_sha:
                return teacher, student
    raise MaestroError(
        f"las reviews de {where} no son del mismo commit: claude en "
        f"{_shas(teachers)}, llm en {_shas(students)}. Lanza la que falta sobre "
        "el mismo commit o elige otro con --commit"
    )


def _of_engine(
    pool: Sequence[ReviewSummary], engine: str, key: str, where: str
) -> list[ReviewSummary]:
    if key:
        chosen = [s for s in pool if s.review_key == key]
        if not chosen:
            raise MaestroError(f"la review {key} no está en el historial de {where}")
        if chosen[0].engine != engine:
            shown = chosen[0].engine or "sin motor"
            raise MaestroError(f"la review {key} es del motor {shown}, no de {engine}")
        return chosen
    found = sorted(
        (s for s in pool if s.engine == engine), key=lambda s: s.finished_at, reverse=True
    )
    if not found:
        unknown = sum(1 for s in pool if not s.engine)
        hint = ""
        if unknown:
            hint = f" ({unknown} del historial no dicen su motor: son anteriores a 036)"
        raise MaestroError(f"no hay ninguna review {engine} de {where} en el historial{hint}")
    return found


def _shas(summaries: Sequence[ReviewSummary]) -> str:
    return ", ".join(dict.fromkeys(s.head_sha[:12] for s in summaries))


# --- Leer los hallazgos -------------------------------------------------------


def hallazgos(values: Mapping[str, Any]) -> list[Vista]:
    """Lo que la review dejó para publicar: `merged` sin los `drop` de la política.

    Sin `merged` (el merge no llegó a escribir) caen los hallazgos crudos, como
    en `outcome_from_state`. Un `drop` sigue en `merged` para la métrica pero no
    se publica (011), así que no es ruido publicado. El cupo y el tope de inline
    no se descuentan: lo que no entra en el comentario sigue contado en él.
    """
    raw = values.get("merged") or values.get("findings") or []
    dropped = {
        str(_field(decision, "finding_id"))
        for decision in values.get("decisions") or []
        if str(_value(_field(decision, "publication"))) == PublicationMode.DROP.value
    }
    views = [Vista.of(item) for item in raw]
    return sorted(
        (view for view in views if view.id not in dropped),
        key=lambda v: (v.file, v.line, v.id),
    )


def _field(item: Any, name: str) -> Any:
    if isinstance(item, Mapping):
        return item.get(name)
    return getattr(item, name, None)


def _value(item: Any) -> Any:
    return getattr(item, "value", item)


# --- Emparejar ----------------------------------------------------------------


def emparejar(
    claude: Sequence[Vista], llm: Sequence[Vista]
) -> tuple[list[Pareja], list[Vista], list[Vista]]:
    """Parejas uno a uno, y lo que queda sin par en cada lado."""
    candidates: list[tuple[float, int, int, int]] = []
    for i, teacher in enumerate(claude):
        for j, student in enumerate(llm):
            if teacher.file != student.file:
                continue
            distance = abs(teacher.line - student.line)
            if distance > BLOCK_MAX_DISTANCE and not _same_title(teacher, student):
                continue
            candidates.append((-_likeness(teacher, student), distance, i, j))
    candidates.sort()
    used_teacher: set[int] = set()
    used_student: set[int] = set()
    pairs: list[Pareja] = []
    for negative, distance, i, j in candidates:
        if i in used_teacher or j in used_student:
            continue
        used_teacher.add(i)
        used_student.add(j)
        pairs.append(Pareja(claude[i], llm[j], distance, round(-negative, 2)))
    pairs.sort(key=lambda p: (p.claude.file, p.claude.line, p.claude.id))
    missed = [v for i, v in enumerate(claude) if i not in used_teacher]
    noise = [v for j, v in enumerate(llm) if j not in used_student]
    return pairs, missed, noise


def _same_title(left: Vista, right: Vista) -> bool:
    key = title_key(left.title)
    return len(key) >= _TITLE_MIN_WORDS and key == title_key(right.title)


def _likeness(left: Vista, right: Vista) -> float:
    """Jaccard de las palabras de título y motivo, sin las vacías de 081."""
    a = set(title_key(f"{left.title} {left.why}"))
    b = set(title_key(f"{right.title} {right.why}"))
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


# --- La comparación entera ----------------------------------------------------


def comparar(
    history: HistoryReader,
    read_values: ValuesReader,
    *,
    repo: str,
    pr_id: int,
    commit: str = "",
    claude_key: str = "",
    llm_key: str = "",
) -> Comparacion:
    summaries = history.recent(limit=HISTORY_WINDOW, repo=repo, pr_id=pr_id)
    teacher, student = elegir(
        summaries,
        repo=repo,
        pr_id=pr_id,
        commit=commit,
        claude_key=claude_key,
        llm_key=llm_key,
    )
    claude = hallazgos(_values_of(read_values, teacher.review_key))
    llm = hallazgos(_values_of(read_values, student.review_key))
    pairs, missed, noise = emparejar(claude, llm)
    pistas = [Pista("no_visto", v) for v in missed] + [Pista("ruido", v) for v in noise]
    return Comparacion(
        repo=repo,
        pr_id=pr_id,
        head_sha=teacher.head_sha,
        claude=_side(teacher, len(claude)),
        llm=_side(student, len(llm)),
        parejas=tuple(pairs),
        pistas=tuple(pistas),
    )


def _values_of(read_values: ValuesReader, review_key: str) -> Mapping[str, Any]:
    # La pasada degradada comparte `review_key` pero tiene su hilo (`:partial`).
    for thread_id in (review_key, f"{review_key}:partial"):
        values = read_values(thread_id)
        if values is not None:
            return values
    raise MaestroError(
        f"el hilo de {review_key} ya no está en el checkpointer: se podó por "
        "retención o se borró desde el escritorio"
    )


def _side(summary: ReviewSummary, count: int) -> Lado:
    return Lado(
        review_key=summary.review_key,
        finished_at=summary.finished_at.isoformat(),
        hallazgos=count,
    )


# --- Salida en terminal -------------------------------------------------------


def render(comparison: Comparacion) -> str:
    c = comparison
    lines = [
        f"Maestro: {c.repo}#{c.pr_id} en {c.head_sha[:12]}",
        f"  claude  {c.claude.review_key}  {c.claude.hallazgos} hallazgo(s)",
        f"  llm     {c.llm.review_key}  {c.llm.hallazgos} hallazgo(s)",
        f"  {len(c.parejas)} pareja(s)",
        "",
    ]
    missed = [p.hallazgo for p in c.pistas if p.tipo == "no_visto"]
    noise = [p.hallazgo for p in c.pistas if p.tipo == "ruido"]
    lines += _section("Defectos que el llm no vio", missed, "claude")
    lines += _section("Ruido que publicó el llm", noise, "llm")
    if c.parejas:
        lines.append("Parejas (mismo sitio en los dos motores):")
        for pair in c.parejas:
            lines.append(
                f"  - {pair.claude.file}:{pair.claude.line} ~ {pair.llm.line}  "
                f"claude «{pair.claude.title}» / llm «{pair.llm.title}»  "
                f"(parecido {pair.parecido:.2f})"
            )
        lines.append("")
    if c.pistas:
        lines.append(
            "Cada pista la confirma una persona antes de redactar un caso sintético (088 D8)."
        )
    else:
        lines.append("Sin pistas: los dos motores coinciden en los sitios.")
    return "\n".join(lines)


def _section(header: str, views: Sequence[Vista], engine: str) -> list[str]:
    lines = [f"{header} ({len(views)}):"]
    if not views:
        lines.append("  (ninguno)")
    for view in views:
        lines.append(
            f"  - [{view.severity}] {view.file}:{view.line}  {view.title}  ({engine}:{view.id})"
        )
    lines.append("")
    return lines


# --- Fuentes reales -----------------------------------------------------------


def open_sources(redis_url: str, database_url: str) -> tuple[HistoryReader, ValuesReader]:
    """El historial de Redis y un lector del checkpointer de Postgres, solo lectura.

    El historial se traga los errores de Redis y devuelve una lista vacía, que
    aquí se leería como «no hay reviews»: por eso se comprueba antes la conexión.
    """
    import redis

    from agent_review.checkpointer import build_reader_checkpointer
    from agent_review.history_store import RedisReviewHistory
    from agent_review.redis_utils import build_redis_client

    client = build_redis_client(redis_url)
    try:
        client.ping()
    except redis.RedisError as exc:
        raise MaestroError(f"el historial vive en Redis y no responde ({exc})") from None
    try:
        saver = build_reader_checkpointer(database_url)
    except Exception as exc:
        raise MaestroError(f"los hallazgos viven en Postgres y no responde ({exc})") from None
    if saver is None:
        raise MaestroError("falta DATABASE_URL: los hallazgos viven en el checkpointer")

    def read_values(thread_id: str) -> Mapping[str, Any] | None:
        tup = saver.get_tuple({"configurable": {"thread_id": thread_id}})
        if tup is None:
            return None
        values = tup.checkpoint.get("channel_values")
        return values if isinstance(values, Mapping) else None

    return RedisReviewHistory(url=redis_url, client=client), read_values
