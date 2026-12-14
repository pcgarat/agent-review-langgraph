from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from agent_review.settings import Settings, get_settings

sys.path.insert(0, str(Path(__file__).resolve().parent))
from panel_accounts import instalar  # noqa: E402

_ROOT = Path(__file__).resolve().parents[1]
# `.env` es el materializado y `secrets/dev.env` el versionado (035): los nombres
# no estan cifrados, asi que basta leer el fichero como texto.
_ENV_FILES = (_ROOT / ".env", _ROOT / "secrets" / "dev.env")


def _claves_del_entorno() -> set[str]:
    """Variables del proceso que `Settings` podria leer.

    Cubre los campos del modelo (pydantic-settings los busca en mayusculas) y las
    claves declaradas en `.env`/`secrets/dev.env`, que incluyen extras que no son
    campos del modelo (p. ej. `REVIEWS_URL`).
    """
    claves = {nombre.upper() for nombre in Settings.model_fields}
    for ruta in _ENV_FILES:
        if not ruta.exists():
            continue
        for linea in ruta.read_text(encoding="utf-8").splitlines():
            nombre = linea.split("=", 1)[0].strip()
            if nombre and not nombre.startswith("#"):
                claves.add(nombre)
    return claves


_CLAVES_DEL_ENTORNO = _claves_del_entorno()


@pytest.fixture(autouse=True)
def aislar_entorno_del_host(
    monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest
) -> Iterator[None]:
    """Hace que la suite no dependa del `.env` ni del entorno del host.

    `Settings` lee `env_file=".env"` (gitignored) y `os.environ`, y las variables
    de entorno ganan al fichero. Sin aislar, un `VCS_PROVIDER=github` local
    cambiaria el repo que admite la API (tumbando la suite), un secreto real
    endureceria la firma del webhook y `ENVIRONMENT=production` haria fallar el
    arranque. Se desactiva el fichero y se borran del proceso las claves que el
    modelo conoce, de modo que manda el valor por defecto del modelo. Cada test
    parte de un estado limpio y `monkeypatch` restaura todo al terminar.

    Los tests `live` quedan fuera: su proposito es ejercer contra un despliegue
    real y necesitan las credenciales del entorno.
    """
    if request.node.get_closest_marker("live") is not None:
        yield
        return

    monkeypatch.setitem(Settings.model_config, "env_file", None)
    for clave in _CLAVES_DEL_ENTORNO:
        monkeypatch.delenv(clave, raising=False)
    # Sin esto manda el default de `Settings` (`...@localhost:5432`): los pools
    # del lifespan y del checkpointer agotan su `timeout=5` por cada test que
    # arranca la app y la suite pasa de ~30 s a ~240 s. Vacio es el modo "sin
    # Postgres" que ya prevé el codigo, no un mock: lo que se prueba no cambia.
    # Redis no se toca: su conexion es perezosa y vaciarlo desmonta la bandeja.
    monkeypatch.setenv("DATABASE_URL", "")
    # El proveedor de fábrica es `github`, que exige `GITHUB_TOKEN` a todo lo que
    # monta el VCS. La suite corre como un despliegue `twg`, que no lo exige en
    # desarrollo; un test de GitHub lo pide con `vcs_provider="github"`.
    monkeypatch.setenv("VCS_PROVIDER", "twg")
    # Un `Settings` cacheado antes de este test (p. ej. el que disparo el fallo)
    # arrastraria valores del host: se descarta para reevaluar el estado limpio.
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def cuentas_del_panel() -> Iterator[None]:
    """Cada test parte de ana (operador) y leo (lector), sin token compartido."""
    instalar()
    yield


@pytest.fixture(autouse=True)
def _sin_espera_entre_reintentos(monkeypatch: pytest.MonkeyPatch) -> None:
    """El reintento por lote del `LlmReviewer` (021 R14) espera de verdad entre
    intentos; en los tests no se duerme."""
    monkeypatch.setattr("agent_review.adapters.llm_reviewer._RETRY_BASE_S", 0.0)
