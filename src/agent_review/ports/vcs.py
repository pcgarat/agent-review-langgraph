from __future__ import annotations

from typing import Protocol, runtime_checkable

from pydantic import BaseModel, Field

from agent_review.domain.models import ReviewComment


class PullRequestInfo(BaseModel):
    repo: str
    pr_id: int
    title: str
    description: str = ""
    source_branch: str
    destination_branch: str
    author: str
    head_sha: str
    # Punta de la rama destino, no la bifurcación. Vacío si el host no lo trae.
    # El lado `base` de una lectura usa `VcsPort.merge_base`, no este SHA.
    base_sha: str = ""
    state: str = "OPEN"
    url: str = ""


class InlineAnchor(BaseModel):
    """Ancla segura para un comentario inline en el diff actual."""

    path: str
    line: int = Field(ge=1)
    from_line: int | None = Field(default=None, ge=1)


class ReviewMarker(BaseModel):
    """Marca que el agente ya publico el resultado de esta review.

    `body` incluye el token de dedupe, asi que el `publish` puede reconocer un
    resultado propio aunque no guarde los ids de los comentarios.
    """

    id: str
    body: str = ""


@runtime_checkable
class VcsPort(Protocol):
    """Adaptador de VCS. Bitbucket via twg hoy; GitHub manana, sin tocar el grafo."""

    def get_pull_request(self, repo: str, pr_id: int) -> PullRequestInfo: ...

    def get_diff(self, repo: str, pr_id: int) -> str:
        """Diff unificado del PR, acotado. Es la entrada de las personas."""
        ...

    def merge_base(self, repo: str, *, head_sha: str, base_sha: str) -> str | None:
        """Ancestro común de `head_sha` y `base_sha`. `None` si el host no lo da.

        `base_sha` es la punta viva de destino: leer el lado `base` ahí enseña
        como «antes del PR» lo que entró en destino después de la bifurcación.
        """
        ...

    def get_file(self, repo: str, path: str, *, ref: str) -> str:
        """Contenido de un fichero en un `ref` (commit/branch). Fase 3: leer el
        fichero al `head_sha` para que el fixer proponga sobre codigo real."""
        ...

    def file_url(self, repo: str, path: str, *, ref: str, line: int) -> str | None:
        """Permalink al fichero en `ref`, anclado a `line`. `None` si el host no
        lo soporta o no hay base web configurada.

        Lo usa el aviso de pausa para enlazar al trozo de codigo de un hallazgo
        sin que el canal conozca el host. Nunca aborta: es un adorno del aviso.
        """
        ...

    def review_comments(self, repo: str, pr_id: int) -> list[ReviewComment] | None:
        """Comentarios de review del PR, con su fichero, línea y commit (065 D8, 098 D9).

        Lista vacía: se miró y no hay. `None`: este host no lo sabe. No es lo
        mismo, y `previous_comments` solo entra cuando la lista tiene algo.
        """
        ...

    def list_review_markers(self, repo: str, pr_id: int) -> list[ReviewMarker]:
        """Comentarios del agente ya publicados en el PR.

        Se usan para no re-publicar el resultado de una review ya hecha (un
        `pipeline_id` nuevo sobre el mismo commit, o un reintento del worker).
        """
        ...

    def resolve_inline_anchor(
        self, repo: str, pr_id: int, *, path: str, text: str
    ) -> InlineAnchor | None:
        """Resuelve path+texto a una linea presente en el diff (lado nuevo).

        Cada host lo resuelve como puede: Bitbucket tiene un endpoint que lo
        delega en el servidor (`prs diff-line`); GitHub no lo tiene y lo calcula
        el adaptador sobre el diff (`resolve_added_line`). El contrato es el
        mismo: `None` cuando no hay coincidencia y el publish manda el hallazgo
        al resumen en vez de inventar una linea.
        """
        ...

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
        """Comentario anclado a una linea del diff. Publico (nunca pending).

        `commit_id` es el commit revisado (`ReviewRequest.head_sha`). GitHub lo
        exige y rechaza el inline si la cabeza del PR ya no es ese commit, porque
        el ancla sale del diff vivo; Bitbucket lo ignora (076).
        """
        ...

    def post_comment(self, repo: str, pr_id: int, body: str) -> None:
        """Comentario general del PR (resumen / indice)."""
        ...

    def post_task(self, repo: str, pr_id: int, body: str) -> None:
        """Tarea accionable ligada al PR, para hallazgos que requieren accion."""
        ...
