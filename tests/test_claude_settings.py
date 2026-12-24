"""La configuración de Claude Code del repo deniega leer los casos apartados (088 AF31).

D11: el analista nunca ve etiquetas, hallazgos ni código de un caso apartado.
Esto evita que los vea por accidente; no es una barrera contra quien los busca.
"""

from __future__ import annotations

import json
import subprocess
from fnmatch import fnmatchcase
from pathlib import Path

from agent_review.migrations import MIGRATIONS

_ROOT = Path(__file__).resolve().parents[1]
_SETTINGS = _ROOT / ".claude" / "settings.json"
_TABLE = "eval_heldout_cases"


def _deny() -> list[str]:
    data = json.loads(_SETTINGS.read_text(encoding="utf-8"))
    return list(data["permissions"]["deny"])


def _denied(command: str) -> bool:
    patterns = [rule[len("Bash(") : -1] for rule in _deny() if rule.startswith("Bash(")]
    return any(fnmatchcase(command, pattern) for pattern in patterns)


def test_solo_deniega_y_no_concede_nada() -> None:
    data = json.loads(_SETTINGS.read_text(encoding="utf-8"))
    assert set(data) == {"permissions"}
    assert set(data["permissions"]) == {"deny"}


def test_la_tabla_denegada_es_la_de_la_migracion() -> None:
    [migration] = [item for item in MIGRATIONS if item.version == 29]

    class _Conn:
        sql = ""

        def execute(self, sql: str, *_a: object) -> None:
            self.sql += sql

    conn = _Conn()
    migration.apply(conn)
    assert f"CREATE TABLE IF NOT EXISTS {_TABLE} (" in conn.sql


def test_deniega_las_ordenes_que_leen_los_apartados() -> None:
    leen = [
        f'docker compose exec -T postgres psql -U reviews -c "SELECT * FROM {_TABLE}"',
        f"psql postgresql://reviews@localhost/reviews -c 'table {_TABLE}'",
        "docker compose exec -T postgres pg_dump -U reviews reviews",
        "docker compose exec -T postgres pg_dumpall -U reviews",
        'uv run python -c "from agent_review.eval_heldout import try_heldout"',
        "python -c 'import agent_review.eval_heldout as h'",
        "python scripts/x.py --store PostgresHeldoutStore",
        "make eval-apartar CASO=/fuera/x-nuevo",
        "uv run --extra dev python scripts/eval.py apartar --caso /fuera/x-nuevo",
    ]
    for command in leen:
        assert _denied(command), command


def test_no_deniega_el_trabajo_de_siempre() -> None:
    libres = [
        "uv run --extra dev pytest -q tests/test_eval_heldout.py",
        "make ci",
        "make eval",
        "make eval-promover CANDIDATA=gr-1234abcd",
        'docker compose exec -T postgres psql -U reviews -c "SELECT * FROM eval_runs"',
    ]
    for command in libres:
        assert not _denied(command), command


def test_el_fichero_esta_versionado() -> None:
    """`.claude/*` se ignora salvo las excepciones de `.gitignore`."""
    ignored = subprocess.run(["git", "check-ignore", "-q", str(_SETTINGS)], cwd=_ROOT, check=False)
    assert ignored.returncode == 1
