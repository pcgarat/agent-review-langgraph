"""Subir la rama comprobada y abrir el PR (090 D3).

Es lo único que usa el token de GitHub. El token viaja en el entorno de `git push`, que
corre como root: no está en el argv, ni en la URL, ni en un fichero.

El repo es público. El título y el cuerpo llevan texto de Claude, así que se tapan los
secretos y se desactivan las menciones, las referencias y el HTML antes de enviarlos.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable, Sequence
from typing import Any

import httpx

from agent_review.adapters.text_utils import shorten_title
from agent_review.analyst.guard import SecretScanner, checked_ref, run_git, scrub
from agent_review.analyst.layout import Layout
from agent_review.analyst.model import (
    SESSION_ID,
    AnalystError,
    AnalystSession,
    GuardResult,
    SessionCancelled,
    branch_of,
)
from agent_review.analyst.verdict import NOT_JUDGED, Verdict
from agent_review.git_remote import clone_remote, credential_env, require_repo

_API_URL = "https://api.github.com"
_FULL_SHA = re.compile(r"[0-9a-f]{40}")
# GitHub rechaza un cuerpo de más de 65 536 caracteres.
_BODY_LIMIT = 65_000
_REPORT_LIMIT = 40_000
_SUMMARY_LIMIT = 4_000
_TITLE_LIMIT = 100
_REASON_LIMIT = 300
_PATHS_SHOWN = 50
# Lo que `git push` necesita de la red del contenedor. Ningún secreto.
_NETWORK_ENV = (
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "NO_PROXY",
    "http_proxy",
    "https_proxy",
    "no_proxy",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
)

_PULL_NUMBER = re.compile(r"/pull/(\d+)$")
# `expectedHeadOid`: si alguien sube otro commit, GitHub ya no lo acepta solo.
_AUTO_MERGE = """
mutation($pull: ID!, $head: GitObjectID!) {
  enablePullRequestAutoMerge(
    input: {pullRequestId: $pull, expectedHeadOid: $head, mergeMethod: MERGE}
  ) { pullRequest { number } }
}
"""

# Un espacio de ancho cero: el texto se lee igual y GitHub deja de interpretarlo.
_ZW = "\u200b"
_DEFUSE = re.compile(
    # Mención, HTML (`</blockquote>` cerraría la cita) y entidad (`&#64;` es una arroba).
    r"(?:@|<(?=[A-Za-z/!?])|&(?=#|[A-Za-z]))(?!\u200b)"
    # `#12`, `GH-12` y la URL de un issue: sin referencia, «closes» no cierra nada.
    r"|#(?=\d)|\bGH-(?=\d)|/(?:issues|pull|discussions|commit)/(?!\u200b)",
    re.IGNORECASE,
)
_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\ud800-\udfff]")


def defuse(text: str) -> str:
    """Desactiva menciones, referencias a issues y HTML. Repetirlo no cambia nada."""
    return _DEFUSE.sub(lambda match: match.group() + _ZW, _plain(text))


def _plain(text: str) -> str:
    return _CONTROL.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))


class GitHubPublisher:
    """`Publisher` contra GitHub. `remote_url`, `api_url` y `client` son para los tests."""

    def __init__(
        self,
        *,
        layout: Layout,
        repo: str,
        token: str,
        base_branch: str = "main",
        api_url: str = _API_URL,
        remote_url: str = "",
        client: httpx.Client | None = None,
        timeout_s: float = 30.0,
        push_timeout_s: float = 120.0,
    ) -> None:
        self._layout = Layout(layout.root.absolute())
        self._repo = require_repo(repo)
        self._token = token.strip()
        self._base = base_branch
        self._api = api_url.rstrip("/")
        self._remote = remote_url
        self._client = client
        self._timeout = timeout_s
        self._push_timeout = push_timeout_s

    def ready(self) -> str:
        return "" if self._token else "falta el token de GitHub del analista (ANALYST_GITHUB_TOKEN)"

    def publish(
        self,
        session: AnalystSession,
        *,
        head_sha: str,
        body: str,
        secrets: Sequence[str],
        cancelled: Callable[[], bool] = lambda: False,
    ) -> str:
        missing = self.ready()
        if missing:
            raise AnalystError(missing)
        if SESSION_ID.fullmatch(session.id) is None:
            raise AnalystError("la sesión no tiene un identificador válido")
        if _FULL_SHA.fullmatch(head_sha) is None:
            raise AnalystError("el commit a subir no es un SHA")
        hidden = [self._token, *secrets]
        # Antes del push: si el texto no se puede publicar, la rama tampoco sale.
        title = _public(session.title, hidden, "el título")
        title = shorten_title(title, _TITLE_LIMIT) or f"Propuesta del analista ({session.id})"
        text = _clip(_public(body, hidden, "el cuerpo"), _BODY_LIMIT)
        branch = branch_of(session.id)
        self._push(session.id, head_sha, branch, hidden)
        # La subida puede tardar minutos. La rama sin PR no propone nada.
        if cancelled():
            raise SessionCancelled()
        return self._open_pull(branch, title, text, hidden)

    def _push(self, session_id: str, head_sha: str, branch: str, hidden: Sequence[str]) -> None:
        outbox = self._layout.outbox
        checked = run_git(outbox, "rev-parse", "--verify", "--quiet", checked_ref(session_id))
        if checked.out.decode("ascii", errors="replace").strip() != head_sha:
            raise AnalystError("ese commit no ha pasado la comprobación de la rama")
        remote = self._remote or clone_remote(self._repo, self._token, provider="github")
        network = {key: os.environ[key] for key in _NETWORK_ENV if key in os.environ}
        pushed = run_git(
            outbox,
            "push",
            "--porcelain",
            "--no-verify",
            "--no-follow-tags",
            "--recurse-submodules=no",
            remote,
            f"{head_sha}:refs/heads/{branch}",
            # Una redirección no se lleva el token a otro sitio.
            config=("http.followRedirects=false",),
            protocols=("https",) if remote.startswith("https://") else ("file",),
            env={**network, **credential_env(self._token)},
            timeout_s=self._push_timeout,
        )
        if pushed.code != 0:
            # El rechazo de una ref sale por stdout; el de la conexión, por stderr.
            detail = pushed.err + "\n" + pushed.out.decode("utf-8", errors="replace")
            raise AnalystError(_push_error(scrub(detail, hidden)))

    def _open_pull(self, branch: str, title: str, body: str, hidden: Sequence[str]) -> str:
        created = self._call(
            "POST",
            json={"title": title, "body": body, "head": branch, "base": self._base},
            hidden=hidden,
        )
        if created.status_code == 201:
            return _pull_url(created)
        if created.status_code == 422:
            # O ya había un PR de esta rama, o la petición no vale.
            owner = self._repo.split("/")[0]
            found = self._call(
                "GET",
                params={"head": f"{owner}:{branch}", "base": self._base, "state": "open"},
                hidden=hidden,
            )
            url = _existing(found, branch)
            if url:
                return url
        raise AnalystError(_api_error(created, hidden))

    def auto_merge(self, session: AnalystSession, *, secrets: Sequence[str]) -> None:
        """Sin un CI obligatorio, GitHub aceptaría el PR en el acto: se comprueba antes."""
        hidden = [self._token, *secrets]
        number = _PULL_NUMBER.search(session.pr_url)
        if number is None:
            raise AnalystError("no se sabe qué PR hay que aceptar")
        if not self._ci_required(hidden):
            raise AnalystError(f"{self._base} no exige el CI en verde: protege la rama en GitHub")
        pull = _json(self._api_call("GET", f"/pulls/{number.group(1)}", hidden=hidden))
        head = pull.get("head")
        if not isinstance(head, dict) or head.get("sha") != session.head_sha:
            raise AnalystError("el PR ya no lleva el commit que se midió")
        answer = self._api_call(
            "POST",
            "",
            url=f"{self._api}/graphql",
            json={
                "query": _AUTO_MERGE,
                "variables": {"pull": pull.get("node_id"), "head": session.head_sha},
            },
            hidden=hidden,
        )
        body = _json(answer)
        if answer.status_code != 200 or body.get("errors") or not body.get("data"):
            detail = scrub(_detail(answer), hidden)[:300]
            raise AnalystError(f"GitHub no deja aceptar el PR solo: {detail}")

    def _ci_required(self, hidden: Sequence[str]) -> bool:
        """Por un *ruleset* o por la protección clásica. Si no se puede saber, no."""
        rules = self._api_call("GET", f"/rules/branches/{self._base}", hidden=hidden)
        found = _payload(rules) if rules.status_code == 200 else None
        for rule in found if isinstance(found, list) else []:
            if isinstance(rule, dict) and rule.get("type") == "required_status_checks":
                parameters = rule.get("parameters")
                if isinstance(parameters, dict) and parameters.get("required_status_checks"):
                    return True
        branch = _json(self._api_call("GET", f"/branches/{self._base}", hidden=hidden))
        protection = branch.get("protection")
        checks = protection.get("required_status_checks") if isinstance(protection, dict) else None
        if not isinstance(checks, dict) or checks.get("enforcement_level") in (None, "off"):
            return False
        return bool(checks.get("contexts") or checks.get("checks"))

    def _call(self, method: str, *, hidden: Sequence[str], **kwargs: Any) -> httpx.Response:
        return self._api_call(
            method,
            "/pulls",
            hidden=hidden,
            failure="la rama está subida, pero GitHub no respondió al abrir el PR",
            **kwargs,
        )

    def _api_call(
        self,
        method: str,
        path: str,
        *,
        hidden: Sequence[str],
        url: str = "",
        failure: str = "GitHub no respondió",
        **kwargs: Any,
    ) -> httpx.Response:
        url = url or f"{self._api}/repos/{self._repo}{path}"
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "agent-review-langgraph",
            "Authorization": f"Bearer {self._token}",
        }
        send = self._client.request if self._client is not None else httpx.request
        try:
            return send(method, url, headers=headers, timeout=self._timeout, **kwargs)
        except httpx.HTTPError as exc:
            detail = scrub(str(exc), hidden)[:200] or type(exc).__name__
            # `from None`: la excepción de httpx lleva la petición, con su cabecera.
            raise AnalystError(f"{failure}: {detail}") from None


def _public(text: str, hidden: Sequence[str], what: str) -> str:
    """Texto que puede salir. Un secreto codificado no se tapa a trozos: se rechaza."""
    # Sin las marcas de `defuse`, que partirían un secreto con una arroba dentro.
    clean = scrub(_plain(text).replace(_ZW, ""), hidden)
    if SecretScanner(hidden).found(clean.encode("utf-8", errors="replace")):
        raise AnalystError(f"{what} del PR lleva un secreto codificado: no se publica nada")
    return defuse(clean)


def _payload(response: httpx.Response) -> object:
    try:
        return response.json()
    except ValueError:
        return None


def _json(response: httpx.Response) -> dict[str, Any]:
    """El objeto que contesta GitHub. Vacío si no es un objeto."""
    found = _payload(response)
    return found if isinstance(found, dict) else {}


def _pull_url(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except ValueError:
        payload = None
    url = payload.get("html_url") if isinstance(payload, dict) else None
    if not isinstance(url, str) or not url.startswith("https://"):
        raise AnalystError("GitHub abrió el PR, pero su respuesta no trae la dirección")
    return url


def _existing(response: httpx.Response, branch: str) -> str:
    if response.status_code != 200:
        return ""
    try:
        items = response.json()
    except ValueError:
        return ""
    for item in items if isinstance(items, list) else []:
        head = item.get("head") if isinstance(item, dict) else None
        # Con el filtro mal escrito, GitHub devuelve todos los PR abiertos.
        if isinstance(head, dict) and head.get("ref") == branch:
            url = item.get("html_url")
            return url if isinstance(url, str) and url.startswith("https://") else ""
    return ""


def _push_error(detail: str) -> str:
    lowered = detail.lower()
    if any(mark in lowered for mark in ("authentication failed", "error: 401", "could not read")):
        return "GitHub no aceptó el token del analista al subir la rama: ¿caducado o mal copiado?"
    if "error: 403" in lowered or "permission to" in lowered:
        return "el token del analista no puede escribir en el repositorio (falta `contents`)"
    if "non-fast-forward" in lowered or "fetch first" in lowered:
        return "la rama ya existe en GitHub con otra historia y no se fuerza"
    if any(mark in lowered for mark in ("could not resolve", "failed to connect", "timed out")):
        return "no se pudo llegar a GitHub para subir la rama"
    # Lo que dice el servidor va en `remote:`; el resto es la crónica de git.
    remote = [line for line in detail.splitlines() if line.startswith("remote:")]
    tail = " ".join(" ".join(remote or [detail]).split())[-300:]
    return f"GitHub rechazó la rama: {tail or 'sin detalle'}"


def _api_error(response: httpx.Response, hidden: Sequence[str]) -> str:
    status = response.status_code
    detail = scrub(_detail(response), hidden)[:300]
    prefix = "la rama está subida, pero GitHub"
    if status == 401:
        return f"{prefix} no aceptó el token al abrir el PR (401): {detail}"
    if status in (403, 404):
        # Con un token sin acceso, GitHub contesta 404 para no confirmar que existe.
        return f"{prefix} no deja abrir el PR ({status}; ¿falta `pull_requests`?): {detail}"
    if status == 422:
        return f"{prefix} no admite el PR (422): {detail}"
    if status == 429 or status >= 500:
        return f"{prefix} falló al abrir el PR ({status}): {detail}"
    return f"{prefix} rechazó el PR ({status}): {detail}"


def _detail(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return "sin detalle"
    if not isinstance(body, dict):
        return "sin detalle"
    parts = [str(body.get("message") or "")]
    errors = body.get("errors")
    for item in errors if isinstance(errors, list) else []:
        parts.append(str(item.get("message") or "") if isinstance(item, dict) else str(item))
    return "; ".join(part for part in parts if part) or "sin detalle"


def _clip(text: str, limit: int) -> str:
    """Recorta por una línea entera: media línea podría dejar medio secreto a la vista."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    kept = cut.rsplit("\n", 1)[0] if "\n" in cut else ""
    return kept.rstrip() + "\n\n(recortado)"


def _quote(text: str, limit: int) -> str:
    """Texto de Claude en una cita: ninguna línea suya puede parecer del proceso."""
    lines = _clip(defuse(text).strip(), limit).splitlines()
    return "\n".join(f"> {line}".rstrip() for line in lines) or "> (vacío)"


def _code(path: str) -> str:
    return "`" + defuse(path).replace("`", "'") + "`"


def pr_body(session: AnalystSession, result: GuardResult) -> str:
    """El cuerpo del PR. Separa lo que cuenta el proceso de lo que dice Claude."""
    usage = session.usage
    parts = [
        f"Propuesta del analista, sesión `{session.id}`. La ha escrito Claude Code y no la "
        "ha revisado nadie.",
        *_verdict_section(session),
    ]
    if result.protected:
        shown = [f"- {_code(path)}" for path in result.protected[:_PATHS_SHOWN]]
        extra = len(result.protected) - _PATHS_SHOWN
        if extra > 0:
            shown.append(f"- y {extra} más")
        parts += [
            "## Rutas protegidas",
            "**Esta rama no se juzga.** Toca lo que decide la medida o a quien la hace, así "
            "que sus cifras no valen como prueba: la revisa una persona.",
            "\n".join(shown),
        ]
    parts += ["## Resumen, según Claude", _quote(session.summary, _SUMMARY_LIMIT)]
    if session.tried:
        tried = "\n".join(
            f"- {_line(item.get('node', '')) or 'sin nodo'}: "
            f"{_line(item.get('hypothesis', ''))} → {_line(item.get('result', ''))}"
            for item in session.tried
        )
        parts += ["## Hipótesis probadas, según Claude", _quote(tried, _SUMMARY_LIMIT)]
    parts += [
        "## Informe de Claude",
        _quote(session.report, _REPORT_LIMIT),
        "## Gasto",
        f"Contado por la pasarela: {usage.calls} llamadas al modelo del grafo, "
        f"{usage.prompt_tokens} tokens de entrada y {usage.completion_tokens} de salida. "
        "No incluye los de Claude Code.",
        f"Ficheros cambiados: {len(result.files)}. Partida `{session.base_sha[:12]}`, "
        f"cabeza `{session.head_sha[:12]}`.",
    ]
    return "\n\n".join(parts) + "\n"


def _verdict_section(session: AnalystSession) -> list[str]:
    """El veredicto del `juez` y su tabla de los vistos.

    De los apartados no sale ni una cifra: el PR es público y la sesión siguiente podría
    leerlo y ajustar contra ellas (D7).
    """
    if not session.verdict:
        return ["**Las cifras son las que midió Claude.** El `juez` no ha contestado."]
    verdict = Verdict.from_dict(session.verdict)
    parts = ["## El juez", f"**Veredicto: {verdict.verdict}.**"]
    # El motivo puede copiar una clave del YAML de Claude: en una línea y como código, para
    # que no pinte otro veredicto. El de los apartados se queda en el escritorio.
    if verdict.reason and verdict.held is None:
        parts[-1] += f" Motivo: {_code(_line(verdict.reason)[:_REASON_LIMIT])}."
    if verdict.verdict == NOT_JUDGED:
        parts.append("Las cifras de este PR son las que midió Claude.")
    if (seen := verdict.seen) is not None and seen.current:
        rows = [
            f"| Vistos ({seen.cases}) | {metric} | {_number(before)} | "
            f"{_number(seen.candidate.get(metric))} | {_number(seen.noise.get(metric))} | "
            f"{seen.verdict} |"
            for metric, before in seen.current.items()
        ]
        head = "| Casos | Métrica | Antes | Con el cambio | Ruido | Grupo |\n" + "|---" * 6 + "|"
        parts.append(head + "\n" + "\n".join(rows))
        parts.append(
            f"Media de {verdict.passes} pasadas en vivo por lado, con el harness de `main`. "
            "Los dos lados corren con la configuración publicada en la instalación, no con la de "
            "fábrica. Un cambio menor que el ruido no cuenta."
        )
    if verdict.held is not None:
        parts.append(
            "El veredicto cuenta también los casos apartados. Sus cifras no se publican: están "
            "en la ficha de la sesión, en el escritorio."
        )
    parts.append(f"Gasto del juez: {verdict.usage.calls} llamadas.")
    return parts


def _number(value: float | None) -> str:
    return "—" if value is None else f"{value:.4g}"


def _line(text: str) -> str:
    return " ".join(text.split())
