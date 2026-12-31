"""Casos del gold set como reviews del escritorio.

Un caso se encola y el worker lo corre con los modelos publicados: el diff y
los árboles salen del directorio versionado, no del VCS del despliegue. No hay
comentarios, avisos ni arreglos. Si se pasa un almacén, el clic abre una
corrida y cada job lleva su `eval_run_id` (069).
"""

from __future__ import annotations

import logging
import re
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TypeVar

import yaml

from agent_review.adapters.diff_parser import parse_unified_diff, resolve_added_line
from agent_review.domain.models import ReviewComment, ReviewRequest
from agent_review.errors import PermanentError
from agent_review.eval_runs import EvalRunStore
from agent_review.ports.context import DEFAULT_CONTEXT_DENYLIST, is_denied
from agent_review.ports.vcs import InlineAnchor, PullRequestInfo, ReviewMarker, VcsPort
from agent_review.queue import ReviewQueue
from agent_review.settings import Settings

logger = logging.getLogger(__name__)

_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_Chat = TypeVar("_Chat")


class GoldsetError(PermanentError):
    """El caso no se puede cargar. Reintentar no lo cambia."""


class GoldsetEmpty(GoldsetError):
    """No hay ningún caso en el directorio."""


def _goldset_candidates() -> tuple[Path, ...]:
    """Repo en desarrollo, y la copia que el Dockerfile deja en la imagen.

    `pip install .` instala el paquete en `site-packages`: `__file__` ya no
    está junto a `tests/eval`. El esquema de hallazgos hace el mismo desvío.
    """
    here = Path(__file__).resolve()
    return (here.parents[2] / "tests" / "eval" / "gold", Path("/app/tests/eval/gold"))


def goldset_root() -> Path:
    """El primer directorio de casos que existe. Si no hay ninguno, el del repo."""
    candidates = _goldset_candidates()
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    return candidates[0]


@dataclass(frozen=True)
class GoldsetCase:
    """Lo que el worker necesita de un caso. Las etiquetas se quedan en el harness."""

    name: str
    title: str
    pr_id: int
    head_sha: str
    base_sha: str
    diff: str
    head: Path | None
    base: Path | None
    # Lo que el PR declara (070 D5). Sin bloque `pr:` en `labels.yaml`, el título es
    # el nombre del caso y el cuerpo va vacío, como antes de este cambio.
    pr_title: str = ""
    pr_description: str = ""


def list_cases(root: Path | None = None) -> tuple[GoldsetCase, ...]:
    """Casos directos del directorio, por nombre."""
    base = (root or goldset_root()).resolve()
    if not base.is_dir():
        return ()
    found: list[GoldsetCase] = []
    for child in sorted(base.iterdir(), key=lambda path: path.name):
        if not child.is_dir() or _NAME.fullmatch(child.name) is None:
            continue
        if not (child / "labels.yaml").is_file() or not (child / "diff.patch").is_file():
            continue
        found.append(load_case(child.name, root=base))
    return tuple(found)


def case_names(root: Path | None = None) -> frozenset[str]:
    """Los nombres de los casos del repo, sin leer lo que llevan dentro."""
    base = root or goldset_root()
    if not base.is_dir():
        return frozenset()
    return frozenset(
        child.name
        for child in base.iterdir()
        if child.is_dir() and _NAME.fullmatch(child.name) is not None
    )


def load_case(name: str, *, root: Path | None = None) -> GoldsetCase:
    """Carga un caso por el nombre de su directorio. Rechaza salirse de la raíz."""
    directory = _case_dir(name, root)
    data = _read_labels(directory / "labels.yaml", name)
    diff_path = directory / "diff.patch"
    if not diff_path.is_file():
        raise GoldsetError(f"el caso {name} no tiene diff.patch")
    diff = _read_text(diff_path, name)
    if diff.strip() == "":
        raise GoldsetError(f"el caso {name} no tiene diff")
    head = _contained_tree(directory / "fixtures" / "head", directory)
    base = _contained_tree(directory / "fixtures" / "base", directory)
    pr_title, pr_description = _pr_block(data.get("pr"), name)
    return GoldsetCase(
        name=name,
        title=str(data["case"]),
        pr_id=_pr_id(data.get("pr_id"), name),
        head_sha=_sha(data.get("head_sha"), "head_sha", name),
        base_sha=_sha(data.get("base_sha"), "base_sha", name),
        diff=diff,
        head=head,
        base=base,
        pr_title=pr_title,
        pr_description=pr_description,
    )


def request_for(case: GoldsetCase) -> ReviewRequest:
    """Una ejecución nueva. El SHA del caso no cambia: el pipeline sí, en cada clic."""
    return ReviewRequest(
        repo=f"goldset/{case.name}",
        pr_id=case.pr_id,
        head_sha=case.head_sha,
        base_sha=case.base_sha,
        pipeline_id=f"gold-{secrets.token_hex(4)}",
        engine="llm",
        goldset=case.name,
    )


GOLDSET_CONFIRM = "Lanzar el gold set gasta tokens: vuelve a pedirlo con confirm"


def launch_estimate(cases: int) -> dict[str, object]:
    """Lo que cuesta lanzar el gold set como reviews, sin llamar al modelo (083 D2).

    Cada caso corre el grafo publicado entero: al menos una llamada por caso, y
    en la práctica una por persona y lote, más el verificador y el orquestador.
    No hay cota por arriba que dar sin leer los diales publicados.
    """
    return {
        "spends": cases > 0,
        "cases": cases,
        "reviewer_calls": cases,
        "verifier_calls_max": 0,
        "calls": cases,
        "at_least": True,
        "detail": [],
        "note": "Cada caso es una review del grafo publicado: una llamada por persona y lote.",
    }


def launch_cases(
    queue: ReviewQueue,
    *,
    actor: str,
    root: Path | None = None,
    runs: EvalRunStore | None = None,
) -> list[ReviewRequest]:
    """Encola todos los casos. Si no hay ninguno, no encola nada.

    Con `runs`, abre la corrida antes de encolar. Si la base no responde, no
    queda ningún job suelto.
    """
    cases = list_cases(root)
    if not cases:
        raise GoldsetEmpty("No hay casos en el gold set")
    pending = [request_for(case) for case in cases]
    if runs is not None:
        run_id = runs.open_run(
            mode="muestra",
            origin="escritorio",
            command="launch",
            config={"name": "publicada"},
            guide_hash="",
            cells=[(request.goldset, "publicada", request.review_key) for request in pending],
            frozen=False,
        )
        pending = [request.model_copy(update={"eval_run_id": run_id}) for request in pending]
    launched: list[ReviewRequest] = []
    try:
        for request in pending:
            queue.enqueue(request)
            logger.info("Gold set lanzado por %s: %s", actor, request.review_key)
            launched.append(request)
    except Exception:
        _close_unlaunched(runs, pending, launched)
        raise
    return launched


def _close_unlaunched(
    runs: EvalRunStore | None,
    pending: list[ReviewRequest],
    launched: list[ReviewRequest],
) -> None:
    """Las celdas que no llegaron a la cola no se quedan abiertas."""
    if runs is None or not pending:
        return
    run_id = pending[0].eval_run_id
    if not run_id:
        return
    done = {item.review_key for item in launched}
    for request in pending:
        if request.review_key in done:
            continue
        try:
            runs.close_cell(
                run_id,
                case_name=request.goldset,
                config_name="publicada",
                review_key=request.review_key,
                invalid="encolado incompleto",
            )
        except Exception:
            logger.exception("No se pudo cerrar la celda no encolada %s", request.review_key)


def goldset_settings(settings: Settings) -> Settings:
    """Esta ejecución solo informa. El dial publicado no se toca."""
    if settings.max_autonomy == "report":
        return settings
    return settings.model_copy(update={"max_autonomy": "report"})


def vcs_for(
    request: ReviewRequest, vcs: VcsPort | None, *, root: Path | None = None
) -> VcsPort | None:
    """El VCS del caso, si el job es del gold set. Un olvido no llama al host real."""
    if not request.goldset or request.forget:
        return vcs
    if isinstance(vcs, GoldsetVcs):
        return vcs
    return GoldsetVcs(load_case(request.goldset, root=root))


def bind_goldset_job(
    request: ReviewRequest,
    vcs: VcsPort | None,
    chat: _Chat,
    *,
    root: Path | None = None,
) -> tuple[ReviewRequest, VcsPort | None, _Chat | None]:
    """Motor `llm`, VCS del caso y sin canal. Un borrado no carga el caso."""
    if not request.goldset or request.forget:
        return request, vcs, chat
    case_vcs = vcs_for(request, vcs, root=root)
    return request.model_copy(update={"engine": "llm"}), case_vcs, None


class GoldsetVcs:
    """`VcsPort` de un caso. Los `post_*` no salen del proceso."""

    def __init__(self, case: GoldsetCase) -> None:
        self.case = case
        self._files = parse_unified_diff(case.diff)

    @property
    def head_root(self) -> Path | None:
        return self.case.head

    @property
    def base_root(self) -> Path | None:
        return self.case.base

    def get_pull_request(self, repo: str, pr_id: int) -> PullRequestInfo:
        return PullRequestInfo(
            repo=repo,
            pr_id=pr_id,
            title=self.case.pr_title or self.case.title,
            description=self.case.pr_description,
            source_branch=self.case.name,
            destination_branch="goldset",
            author="goldset",
            head_sha=self.case.head_sha,
            base_sha=self.case.base_sha,
            url="",
        )

    def get_diff(self, repo: str, pr_id: int) -> str:
        del repo, pr_id
        return self.case.diff

    def merge_base(self, repo: str, *, head_sha: str, base_sha: str) -> str | None:
        del repo
        if head_sha == self.case.head_sha and base_sha == self.case.base_sha:
            return self.case.base_sha
        return None

    def get_file(self, repo: str, path: str, *, ref: str) -> str:
        del repo
        root = self.case.head
        if ref == self.case.base_sha:
            root = self.case.base
        elif ref != self.case.head_sha:
            return ""
        if root is None or is_denied(path, DEFAULT_CONTEXT_DENYLIST):
            return ""
        base = root.resolve()
        target = (base / path).resolve()
        if target != base and base not in target.parents:
            return ""
        if not target.is_file():
            return ""
        return target.read_text(encoding="utf-8", errors="replace")

    def file_url(self, repo: str, path: str, *, ref: str, line: int) -> str | None:
        del repo, path, ref, line
        return None

    def review_comments(self, repo: str, pr_id: int) -> list[ReviewComment] | None:
        """Un caso sintético no tiene comentarios de review previos."""
        del repo, pr_id
        return None

    def list_review_markers(self, repo: str, pr_id: int) -> list[ReviewMarker]:
        del repo, pr_id
        return []

    def resolve_inline_anchor(
        self, repo: str, pr_id: int, *, path: str, text: str
    ) -> InlineAnchor | None:
        del repo, pr_id
        file_diff = self._files.get(path)
        if file_diff is None:
            return None
        line = resolve_added_line(file_diff.added, text)
        if line is None:
            return None
        return InlineAnchor(path=path, line=line)

    def post_inline_comment(
        self,
        repo: str,
        pr_id: int,
        *,
        path: str,
        line: int,
        body: str,
        commit_id: str,
        from_line: int | None = None,
    ) -> None:
        del repo, pr_id, path, line, body, commit_id, from_line

    def post_comment(self, repo: str, pr_id: int, body: str) -> None:
        del repo, pr_id, body

    def post_task(self, repo: str, pr_id: int, body: str) -> None:
        del repo, pr_id, body


def _contained_tree(path: Path, case_dir: Path) -> Path | None:
    """El árbol del caso, si sigue dentro del directorio. Un enlace que sale, no."""
    if not path.is_dir():
        return None
    resolved = path.resolve()
    root = case_dir.resolve()
    if resolved != root and root not in resolved.parents:
        return None
    return path


def _case_dir(name: str, root: Path | None) -> Path:
    if _NAME.fullmatch(name) is None:
        raise GoldsetError(f"nombre de caso no admitido: {name!r}")
    base = (root or goldset_root()).resolve()
    path = (base / name).resolve()
    if path.parent != base or not path.is_dir():
        raise GoldsetError(f"el caso {name} no está en el gold set")
    return path


def _read_labels(path: Path, name: str) -> dict[str, Any]:
    if not path.is_file():
        raise GoldsetError(f"el caso {name} no tiene labels.yaml")
    try:
        loaded = yaml.safe_load(_read_text(path, name))
    except yaml.YAMLError as exc:
        raise GoldsetError(f"el caso {name} tiene un labels.yaml ilegible: {exc}") from exc
    if not isinstance(loaded, dict):
        raise GoldsetError(f"el caso {name} tiene un labels.yaml ilegible")
    title = loaded.get("case")
    if not isinstance(title, str) or title.strip() == "":
        raise GoldsetError(f"el caso {name} no declara case")
    return loaded


def _pr_block(value: object, name: str) -> tuple[str, str]:
    """`pr:` del caso: título y cuerpo que devuelve su VCS (070).

    Sin bloque, el título es el nombre del caso y el cuerpo va vacío: un caso
    antiguo se lee como hoy.
    """
    if value is None:
        return name, ""
    if not isinstance(value, Mapping):
        raise GoldsetError(f"el caso {name} tiene un pr ilegible")
    title = value.get("title")
    description = value.get("description")
    return (
        title.strip() if isinstance(title, str) else name,
        description.strip() if isinstance(description, str) else "",
    )


def _read_text(path: Path, name: str) -> str:
    """Un fichero del caso que no se lee es un caso roto, no un error del worker."""
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise GoldsetError(f"el caso {name} no puede leer {path.name}: {exc}") from exc


def _pr_id(value: object, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise GoldsetError(f"el caso {name} no declara pr_id")
    return value


def _sha(value: object, field: str, name: str) -> str:
    if not isinstance(value, str) or value.strip() == "":
        raise GoldsetError(f"el caso {name} no declara {field}")
    return value.strip()
