"""URL de clonado por `https` según el VCS (`VCS_PROVIDER`).

La comparten `claude-runner` (checkout de la skill) y `sandbox-runner` (workspace
de lectura y clon del fix). Sin token, la URL va sin credenciales: sirve para un
repo público, y en uno privado el `git fetch` falla con un error claro en vez de
mandar un usuario sin contraseña al host equivocado.
"""

from __future__ import annotations

from urllib.parse import quote


def clone_url(repo: str, token: str, *, provider: str = "twg") -> str:
    """`repo` es `owner/name` (GitHub) o `workspace/repo` (Bitbucket)."""
    token = quote(token.strip(), safe="")
    if provider == "github":
        if not token:
            return f"https://github.com/{repo}.git"
        # `x-access-token` es el usuario que GitHub acepta para un token.
        return f"https://x-access-token:{token}@github.com/{repo}.git"
    if not token:
        return f"https://bitbucket.org/{repo}.git"
    # `x-token-auth` es el usuario que Bitbucket acepta para un access token.
    return f"https://x-token-auth:{token}@bitbucket.org/{repo}.git"
