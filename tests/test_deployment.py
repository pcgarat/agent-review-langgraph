"""Foto del entorno que el escritorio enseña en Despliegue.

El catálogo tiene que cubrir cada campo que no es dial. Un secreto no puede
aparecer en el JSON, ni siquiera dentro de la ayuda.
"""

from __future__ import annotations

import json
from collections import Counter

from agent_review.deployment import (
    CATALOG,
    MAX_PER_GROUP,
    SECTION_ORDER,
    catalog_names,
    deployment_for_panel,
    deployment_snapshot,
    env_only_names,
    non_dial_fields,
)
from agent_review.settings import Settings


def test_el_catalogo_cubre_lo_que_no_es_dial() -> None:
    assert catalog_names() == non_dial_fields()
    assert env_only_names() == {"POSTGRES_PASSWORD", "REVIEWS_URL", "NAN_API_KEY"}
    assert len({slot.name for slot in CATALOG}) == len(CATALOG)


def test_cada_bloque_cabe_en_una_mirada() -> None:
    counts: Counter[tuple[str, str]] = Counter((slot.section, slot.group) for slot in CATALOG)
    assert counts.most_common(1)[0][1] <= MAX_PER_GROUP
    assert {slot.section for slot in CATALOG} == set(SECTION_ORDER)
    previous: tuple[str, str] | None = None
    closed: set[tuple[str, str]] = set()
    for slot in CATALOG:
        key = (slot.section, slot.group)
        if key == previous:
            continue
        assert key not in closed, f"el bloque {key} queda partido en el catálogo"
        if previous is not None:
            closed.add(previous)
        previous = key


def test_un_secreto_no_viaja_y_la_url_pierde_la_contrasena(monkeypatch) -> None:
    monkeypatch.setenv("POSTGRES_PASSWORD", "pg-secreta")
    monkeypatch.setenv("NAN_API_KEY", "nan-secreta")
    monkeypatch.setenv("REVIEWS_URL", "http://localhost:8000")
    settings = Settings(
        llm_api_key="sk-super-secreta",
        github_token="ghp-super-secreta",
        database_url="postgresql://reviews:db-secreta@postgres:5432/reviews",
        redis_url="redis://:redis-secreta@redis:6379/0",
        claude_runner_url="http://claude-runner:8098",
    )

    body = json.dumps(deployment_snapshot(settings), ensure_ascii=False)

    leaked = (
        "sk-super-secreta",
        "ghp-super-secreta",
        "pg-secreta",
        "nan-secreta",
        "db-secreta",
        "redis-secreta",
    )
    for secret in leaked:
        assert secret not in body
    items = {item["name"]: item for item in deployment_snapshot(settings)["items"]}  # type: ignore[index]
    assert items["llm_api_key"] == {
        **{key: items["llm_api_key"][key] for key in ("name", "label", "help", "section", "group")},
        "kind": "secret",
        "configured": True,
    }
    assert items["github_token"]["configured"] is True
    assert items["postgres_password"]["configured"] is True
    assert items["nan_api_key"]["kind"] == "secret"
    assert "value" not in items["llm_api_key"]
    assert items["database_url"]["value"] == "postgresql://reviews:***@postgres:5432/reviews"
    assert items["redis_url"]["value"] == "redis://***@redis:6379/0"
    assert items["claude_runner_url"]["value"] == "http://claude-runner:8098"
    assert items["reviews_url"]["value"] == "http://localhost:8000"
    assert items["twg_token"]["configured"] is False
    assert "log_level" not in items


def test_sin_anuncio_el_panel_no_inventa_defaults() -> None:
    shown = deployment_for_panel(None, Settings(stack_status_url="http://stack-status:8097"))
    assert shown == {"announced": False, "items": []}


def test_el_panel_sustituye_el_lector_de_contenedores_que_el_worker_no_tiene() -> None:
    announced = deployment_snapshot(Settings())
    shown = deployment_for_panel(announced, Settings(stack_status_url="http://stack-status:8097"))
    items = {item["name"]: item for item in shown["items"]}  # type: ignore[index]
    assert items["stack_status_url"]["value"] == "http://stack-status:8097"
    assert "sk-" not in json.dumps(shown)
