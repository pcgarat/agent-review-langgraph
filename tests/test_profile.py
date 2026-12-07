from __future__ import annotations

from pathlib import Path

from documents import yaml_document

from agent_review.profile import (
    ci_image_digest,
    context_doc_paths,
    context_docs,
    fix_recipes,
    load_profile,
    sandbox_timeout_s,
    validate_profile,
)
from agent_review.settings import Settings

_PROFILE = Path("tests/fixtures/repo_profile.emotivoo-v2.yaml")


def test_perfil_versionado_cumple_el_contrato() -> None:
    import yaml

    profile = yaml.safe_load(_PROFILE.read_text(encoding="utf-8"))
    assert validate_profile(profile) == [], "el perfil de produccion debe ser valido"


def test_perfil_versionado_declara_las_claves_de_criticas() -> None:
    import yaml

    profile = yaml.safe_load(_PROFILE.read_text(encoding="utf-8"))
    # La barrera de ingesta (B4) depende de `expected_tools`; sin el, la review
    # degradaria en silencio. El orden de verificacion vive en `verify`.
    assert profile["expected_tools"], "sin expected_tools la barrera de ingesta se rompe"
    assert profile["verify"], "sin verify el sandbox no sabe que comprobar"
    assert "targeted" in profile["checks"], "la review dirigida necesita checks.targeted"
    assert profile["sandbox"]["timeout_s"] > 0


def test_clave_desconocida_es_un_problema_de_contrato() -> None:
    problems = validate_profile({"repo": "r", "expected_tool": ["phpstan"]})
    assert any("desconocida" in problem for problem in problems)


def test_tipo_equivocado_es_un_problema_de_contrato() -> None:
    assert validate_profile({"repo": "r", "expected_tools": "phpstan"})
    assert validate_profile({"repo": "r", "checks": ["typecheck"]})
    assert validate_profile({"repo": "r", "setup": [1, 2]})


def test_falta_repo_es_un_problema_de_contrato() -> None:
    assert validate_profile({"expected_tools": ["phpstan"]})


def test_perfil_vacio_cumple_aunque_sea_degradado() -> None:
    # `{}` es "sin perfil", no un error de esquema; la degradacion la decide el
    # arranque (build_reviewers cae a null), no el validador.
    assert validate_profile({}) == ["falta 'repo' (identidad del perfil)"]


def test_load_profile_registra_los_problemas(tmp_path: Path, caplog) -> None:
    profile = tmp_path / "p.yaml"
    profile.write_text("repo: r\ntypo: 1\n", encoding="utf-8")
    with caplog.at_level("WARNING"):
        loaded = load_profile(Settings(repo_profile=yaml_document(profile)))
    assert loaded["repo"] == "r"
    assert any("clave desconocida" in record.message for record in caplog.records)


def test_fix_recipes_manda_el_perfil(tmp_path: Path) -> None:
    profile = tmp_path / "p.yaml"
    profile.write_text("repo: r\nverify: [targeted, typecheck]\n", encoding="utf-8")
    settings = Settings(repo_profile=yaml_document(profile), fix_recipes="lint,tests")
    assert fix_recipes(settings) == ["targeted", "typecheck"]


def test_fix_recipes_cae_al_env_sin_perfil(tmp_path: Path) -> None:
    settings = Settings(
        repo_profile=yaml_document(tmp_path / "no-existe.yaml"), fix_recipes="lint,tests"
    )
    assert fix_recipes(settings) == ["lint", "tests"]


def test_fix_recipes_prioriza_la_inyeccion_explicita(tmp_path: Path) -> None:
    profile = tmp_path / "p.yaml"
    profile.write_text("repo: r\nverify: [targeted]\n", encoding="utf-8")
    settings = Settings(repo_profile=yaml_document(profile))
    assert fix_recipes(settings, names=["typecheck"]) == ["typecheck"]


def test_ci_image_digest_solo_acepta_sha256() -> None:
    assert ci_image_digest({"ci_image_digest": "sha256:deadbeef"}) == "sha256:deadbeef"
    # Un tag mutable no es un digest: verificar con el seria ejecutar otra imagen.
    assert ci_image_digest({"ci_image_digest": "latest"}) == ""
    assert ci_image_digest({"ci_image_digest": "sha256:"}) == ""
    assert ci_image_digest({}) == ""


def test_resolve_ci_image_compone_la_referencia_pinada() -> None:
    from agent_review.profile import resolve_ci_image

    profile = {"ci_image": "reg.io/x/ci:latest", "ci_image_digest": "sha256:abc"}
    assert resolve_ci_image(profile) == "reg.io/x/ci@sha256:abc"
    # El puerto del host no es un tag: no se recorta.
    profile = {"ci_image": "reg.io:5000/x/ci:1.2", "ci_image_digest": "sha256:abc"}
    assert resolve_ci_image(profile) == "reg.io:5000/x/ci@sha256:abc"
    assert resolve_ci_image({"ci_image": "reg.io/x/ci:latest"}) is None
    assert resolve_ci_image({"ci_image_digest": "sha256:abc"}) is None


def test_sandbox_timeout_manda_el_perfil(tmp_path: Path) -> None:
    profile = tmp_path / "p.yaml"
    profile.write_text("repo: r\nsandbox:\n  timeout_s: 42\n", encoding="utf-8")
    settings = Settings(repo_profile=yaml_document(profile), sandbox_timeout_s=1200.0)
    assert sandbox_timeout_s(settings) == 42.0


def test_sandbox_timeout_cae_al_env_sin_perfil(tmp_path: Path) -> None:
    settings = Settings(
        repo_profile=yaml_document(tmp_path / "no-existe.yaml"), sandbox_timeout_s=99.0
    )
    assert sandbox_timeout_s(settings) == 99.0


def test_scope_classes_valida_clase_y_globs() -> None:
    from agent_review.profile import scope_classes

    ok = {"repo": "r", "scope": {"classes": {"config": ["infra/**"]}}}
    assert validate_profile(ok) == []
    assert scope_classes(ok) == {"config": ["infra/**"]}

    mala = {"repo": "r", "scope": {"classes": {"raro": ["x"]}, "otra": 1}}
    problems = validate_profile(mala)
    assert any("clase desconocida 'raro'" in p for p in problems)
    assert any("clave desconocida 'otra'" in p for p in problems)
    # Un perfil invalido no tumba el scope: se ignora lo que no encaja.
    assert scope_classes(mala) == {}
    assert scope_classes(None) == {}


def test_context_docs_valida_y_extrae(tmp_path: Path) -> None:
    # 008 CX7: mapa opcional; invalido → warning de contrato y extractor vacio.
    ok = {
        "repo": "r",
        "context_docs": {
            "glossary": "CONTEXT.md",
            "decisions": ["docs/adr/0013-secretos-por-entorno-fail-closed.md"],
            "extra": ["docs/operacion.md#2"],
        },
    }
    assert validate_profile(ok) == []
    assert context_docs(ok)["glossary"] == "CONTEXT.md"
    assert context_doc_paths(context_docs(ok)) == [
        "CONTEXT.md",
        "docs/adr/0013-secretos-por-entorno-fail-closed.md",
        "docs/operacion.md#2",
    ]
    assert context_docs({}) == {}
    assert context_docs(None) == {}
    assert context_doc_paths({}) == []

    mala = {"repo": "r", "context_docs": {"decisions": "solo-uno", "typo": 1}}
    problems = validate_profile(mala)
    assert any("context_docs.decisions" in p for p in problems)
    assert any("clave desconocida 'typo'" in p for p in problems)
    assert context_docs(mala) == {}


def test_el_perfil_de_fabrica_es_el_versionado() -> None:
    """040 D7: el dial `repo_profile` arranca con lo que sembró la migración 0007."""
    assert Settings(_env_file=None).repo_profile == yaml_document(_PROFILE)


def test_parse_profile_acepta_un_documento_o_una_ruta(tmp_path: Path) -> None:
    import pytest

    from agent_review.profile import ProfileError, parse_profile

    document = yaml_document(_PROFILE)
    assert parse_profile(document) == document
    assert parse_profile(_PROFILE) == document
    with pytest.raises(ProfileError, match="falta 'repo'"):
        parse_profile({"verify": ["lint"]})
    with pytest.raises(ProfileError, match="clave desconocida"):
        parse_profile({"repo": "r", "typo": 1})
    roto = tmp_path / "roto.yaml"
    roto.write_text("repo: [sin cerrar\n", encoding="utf-8")
    with pytest.raises(ProfileError, match="YAML"):
        parse_profile(roto)


def test_scope_surfaces_valida_persona_y_globs() -> None:
    from agent_review.profile import scope_surfaces

    ok = {"repo": "r", "scope": {"surfaces": {"data_migration": ["**/*.dql"]}}}
    assert validate_profile(ok) == []
    assert scope_surfaces(ok) == {"data_migration": ["**/*.dql"]}
    unknown = {"scope": {"surfaces": {"nadie": ["x"]}}}
    assert any("persona desconocida" in p for p in validate_profile(unknown))
    assert scope_surfaces(unknown) == {}
    bad = {"scope": {"surfaces": {"testing": "x"}}}
    assert any("lista de globs" in p for p in validate_profile(bad))
    assert scope_surfaces(None) == {}
