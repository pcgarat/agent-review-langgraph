"""Repone la contraseña de una cuenta del panel. Exige shell y Postgres.

Se usa cuando el único operador olvidó la clave: no abre un puerto. Lee dos
líneas por stdin, el nombre y la contraseña nueva, y escribe el hash.

    printf '%s\\n%s\\n' ana 'clave-nueva-larga' | python -m agent_review.panel_password
"""

from __future__ import annotations

import sys

from agent_review.settings import get_settings
from agent_review.web.accounts import AccountRejected, PostgresAccounts


def main() -> int:
    username = sys.stdin.readline()
    password = sys.stdin.readline()
    if password.endswith("\n"):
        password = password[:-1]
    username = username.strip()
    store = PostgresAccounts(get_settings().database_url)
    try:
        try:
            changed = store.reset_password(username, password)
        except AccountRejected as exc:
            print(exc.detail, file=sys.stderr)
            return 1
    finally:
        store.close()
    if not changed:
        print(f"No hay un usuario {username.strip().lower()}", file=sys.stderr)
        return 1
    print(f"Contraseña actualizada para {username.strip().lower()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
