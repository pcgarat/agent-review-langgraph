"""Cliente HTTP del worker hacia el servicio `claude-runner` (025 R3).

El worker no ejecuta el CLI: pide stdout y valida. Los códigos distinguen
tiempo agotado, cupo y proceso caído.
"""

from __future__ import annotations

import httpx

from agent_review import tracing
from agent_review.ports.claude import (
    ClaudeCeiling,
    ClaudeClusterLimited,
    ClaudeProcessCrashed,
    ClaudeQuotaExceeded,
    ClaudeSessionRejected,
    ClaudeTimeout,
)
from agent_review.settings import is_missing


class HttpClaudeRunner:
    """`POST /run` del servicio. El cuerpo de respuesta es stdout sin validar."""

    def __init__(
        self,
        *,
        url: str,
        token: str,
        timeout_s: float,
        client: httpx.Client | None = None,
    ) -> None:
        self._url = url.rstrip("/")
        self._token = token.strip()
        self._timeout = timeout_s
        self._client = client

    def run(
        self,
        *,
        repo: str,
        pr_id: int,
        head_sha: str,
        base_sha: str,
        max_turns: int | None = None,
        timeout_s: float | None = None,
        model: str | None = None,
        instructions: str | None = None,
    ) -> str:
        # Un *run* por llamada en LangSmith (079): la duración y el resultado. El
        # runner no reporta `usage`, así que no hay tokens.
        inputs: dict[str, object] = {
            "repo": repo,
            "pr_id": pr_id,
            "head_sha": head_sha,
            "base_sha": base_sha,
            "max_turns": max_turns,
            "timeout_s": timeout_s,
            "model": model,
            "instructions": instructions,
        }
        metadata = {"ls_model_name": model} if model else None
        with tracing.boundary_run(
            "claude-runner", run_type="chain", inputs=inputs, metadata=metadata
        ) as run:
            stdout = self._post_run(
                repo=repo,
                pr_id=pr_id,
                head_sha=head_sha,
                base_sha=base_sha,
                max_turns=max_turns,
                timeout_s=timeout_s,
                model=model,
                instructions=instructions,
            )
            run.finish({"stdout": stdout})
        return stdout

    def _post_run(
        self,
        *,
        repo: str,
        pr_id: int,
        head_sha: str,
        base_sha: str,
        max_turns: int | None,
        timeout_s: float | None,
        model: str | None,
        instructions: str | None,
    ) -> str:
        headers: dict[str, str] = {}
        if self._token and not is_missing(self._token):
            headers["Authorization"] = f"Bearer {self._token}"
        own = self._client is None
        client = self._client or httpx.Client()
        body: dict[str, object] = {
            "repo": repo,
            "pr_id": pr_id,
            "head_sha": head_sha,
            "base_sha": base_sha,
        }
        # Solo lo publicado. Omitirlo deja al runner con su entorno.
        if max_turns is not None:
            body["max_turns"] = max_turns
        if timeout_s is not None:
            body["timeout_s"] = timeout_s
        # El modelo de esta review (036 D15). Sin él, el runner usa su entorno.
        if model:
            body["model"] = model
        # El prompt publicado del rol `cli` (041). Vacío: el runner usa la fábrica.
        if instructions and instructions.strip():
            body["instructions"] = instructions
        wait = self._timeout if timeout_s is None else timeout_s
        try:
            try:
                response = client.post(
                    f"{self._url}/run",
                    json=body,
                    headers=headers,
                    timeout=wait + 30,
                )
            except httpx.TimeoutException as exc:
                raise ClaudeTimeout("el servicio claude-runner no respondio") from exc
            except httpx.RequestError as exc:
                raise ClaudeProcessCrashed("el servicio claude-runner no esta alcanzable") from exc
            if response.status_code == 429:
                raise ClaudeQuotaExceeded(_with_detail("cupo de claude agotado", response))
            if response.status_code == 503:
                raise ClaudeClusterLimited(_with_detail("el cluster limito la llamada", response))
            if response.status_code == 504:
                raise ClaudeCeiling(_with_detail("claude llego al techo", response))
            if response.status_code == 409:
                raise ClaudeSessionRejected(_with_detail("el token de Claude no vale", response))
            if response.status_code == 408:
                raise ClaudeTimeout(_with_detail("claude excedio el tiempo de pared", response))
            if response.status_code != 200:
                raise ClaudeProcessCrashed(
                    _with_detail(f"claude-runner respondio {response.status_code}", response)
                )
            try:
                payload = response.json()
            except ValueError as exc:
                raise ClaudeProcessCrashed("el servicio no devolvio JSON") from exc
            stdout = payload.get("stdout") if isinstance(payload, dict) else None
            if not isinstance(stdout, str):
                raise ClaudeProcessCrashed("el servicio no devolvio stdout")
            return stdout
        finally:
            if own:
                client.close()

    def active(self, model: str | None = None) -> bool:
        """`GET /session`: sí o no. Un fallo de red cuenta como no."""
        return self.blocker(model) is None

    def healthy(self) -> bool:
        """`GET /healthz`: el servicio responde. No mira la sesión ni el gateway."""
        own = self._client is None
        client = self._client or httpx.Client()
        try:
            response = client.get(f"{self._url}/healthz", timeout=5)
        except httpx.HTTPError:
            return False
        finally:
            if own:
                client.close()
        return response.status_code == 200

    def blocker(self, model: str | None = None) -> str | None:
        """`GET /session?model=`: `None` si se puede correr, o el motivo para aparcar.

        Con `model`, por el destino de ese modelo (036 D15); sin él, por el del
        entorno del runner. Un fallo de red o una respuesta sin `reason` cuenta
        como `session`, que es lo que el worker hacía antes de que el runner dijera
        el motivo.
        """
        headers: dict[str, str] = {}
        if self._token and not is_missing(self._token):
            headers["Authorization"] = f"Bearer {self._token}"
        own = self._client is None
        client = self._client or httpx.Client()
        try:
            try:
                response = client.get(
                    f"{self._url}/session",
                    headers=headers,
                    params={"model": model} if model else None,
                    timeout=5,
                )
            except httpx.HTTPError:
                return "session"
            if response.status_code != 200:
                return "session"
            try:
                payload = response.json()
            except ValueError:
                return "session"
            if not isinstance(payload, dict):
                return "session"
            if payload.get("active"):
                return None
            return "gateway" if payload.get("reason") == "gateway" else "session"
        finally:
            if own:
                client.close()


def _with_detail(message: str, response: httpx.Response) -> str:
    """Añade el `detail` del runner. Sin esto un 502 solo dice el código."""
    detail = _response_detail(response)
    if not detail:
        return message
    return f"{message}: {detail}"


def _response_detail(response: httpx.Response) -> str:
    raw: object = None
    try:
        raw = response.json()
    except ValueError:
        raw = None
    if isinstance(raw, dict):
        detail = raw.get("detail")
        if isinstance(detail, str):
            text = detail
        elif detail is None:
            text = ""
        else:
            text = str(detail)
    elif isinstance(raw, str):
        text = raw
    else:
        text = response.text
    return text.replace("\x00", "").strip()[-500:]
