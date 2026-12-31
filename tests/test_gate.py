"""Puerta de entrada de las personas (048 D2)."""

from __future__ import annotations

import pytest

from agent_review.domain.models import SkipReason
from agent_review.gate import (
    DEPTH_FLOOR_CHURN,
    STANDARDS_FILES,
    STANDARDS_MAX_DIRS,
    admit,
    ci_change,
    depth_floor,
    persona_lines,
    standards_candidates,
)
from agent_review.scope import merge_ignore_patterns, prioritize_diff


def _block(path: str, *added: str, old: str | None = None) -> str:
    body = "".join(f"+{line}\n" for line in added) or "+x\n"
    count = max(1, len(added))
    return (
        f"diff --git a/{old or path} b/{path}\n"
        f"--- a/{old or path}\n"
        f"+++ b/{path}\n"
        f"@@ -0,0 +1,{count} @@\n"
        f"{body}"
    )


def _admit(diff: str, roles: list[str], **kwargs: object) -> tuple[dict[str, str], list[str]]:
    filtered, coverage = prioritize_diff(diff, merge_ignore_patterns(""))
    result = admit(roles, filtered, coverage, **kwargs)  # type: ignore[arg-type]
    return result.admitted, result.declined


def test_codigo_sin_swift_admite_tres_de_cuatro_con_su_motivo() -> None:
    diff = _block("src/app/Service.php", "return 1;")
    admitted, declined = _admit(diff, ["correctness", "security", "testing", "swift_ios"])
    assert list(admitted) == ["correctness", "security", "testing"]
    assert admitted["testing"] == "hay ficheros de código"
    assert declined == ["swift_ios"]


@pytest.mark.parametrize(
    ("path", "role"),
    [
        ("migrations/Version20241201.php", "data_migration"),
        ("app/migrations/Version20241201.php", "data_migration"),
        ("assets/controllers/hello_controller.js", "julik_frontend_races"),
        ("front/assets/controllers/hello_controller.js", "julik_frontend_races"),
        (".claude/settings.json", "agent_native"),
        ("tools/.claude/settings.json", "agent_native"),
        ("schema.sql", "data_migration"),
        ("db/schema.sql", "data_migration"),
    ],
)
def test_los_patrones_casan_en_la_raiz_y_en_un_subdirectorio(path: str, role: str) -> None:
    admitted, _ = _admit(_block(path), [role])
    assert role in admitted
    assert f"`{path}`" in admitted[role]


def test_un_fichero_ignorado_no_despierta_a_nadie() -> None:
    admitted, declined = _admit(
        _block("package-lock.json"), ["correctness", "julik_frontend_races", "agent_native"]
    )
    assert admitted == {}
    assert declined == ["correctness", "julik_frontend_races", "agent_native"]


def test_un_patron_del_perfil_despierta_a_su_rol() -> None:
    diff = _block("infra/queries/report.dql")
    admitted, _ = _admit(diff, ["data_migration"])
    assert admitted == {}
    admitted, _ = _admit(diff, ["data_migration"], surfaces={"data_migration": ["**/*.dql"]})
    assert admitted["data_migration"].endswith("(perfil)")


def test_un_cambio_solo_de_docs_despierta_a_las_fijas_y_a_criterios() -> None:
    diff = _block("docs/guia.md", "texto")
    roles = ["correctness", "testing", "performance", "data_migration", "project_standards"]
    admitted, declined = _admit(diff, roles, context_docs={"glossary": "CONTEXT.md"})
    assert list(admitted) == ["correctness", "project_standards"]
    assert declined == ["testing", "performance", "data_migration"]


def test_testing_no_entra_por_un_cambio_solo_de_configuracion() -> None:
    admitted, _ = _admit(_block("docker-compose.yml", "x: 1"), ["testing", "reliability"])
    assert list(admitted) == ["reliability"]


def test_los_umbrales_de_churn() -> None:
    small = _block("src/a.py", *["x = 1"] * 49)
    medium = _block("src/a.py", *["x = 1"] * 50)
    large = _block("src/a.py", *["x = 1"] * 200)
    roles = ["adversarial", "maintainability"]
    assert _admit(small, roles)[0] == {}
    assert list(_admit(medium, roles)[0]) == ["adversarial"]
    assert list(_admit(large, roles)[0]) == ["adversarial", "maintainability"]


def test_mantenibilidad_entra_si_se_mueve_un_fichero_de_codigo() -> None:
    moved = _block("src/nuevo/a.py", "x = 1", old="src/viejo/a.py")
    admitted, _ = _admit(moved, ["maintainability"])
    assert admitted["maintainability"] == "renombra o mueve `src/nuevo/a.py`"


def test_despliegue_exige_migracion_y_ddl_arriesgado() -> None:
    safe = _block("migrations/V1.sql", "CREATE TABLE t (id int);")
    risky = _block("migrations/V2.sql", "alter table t drop column x;")
    assert _admit(safe, ["deployment_verification"])[0] == {}
    admitted, _ = _admit(risky, ["deployment_verification"])
    assert "DROP" in admitted["deployment_verification"]
    no_migration = _block("src/a.py", "sql = 'DROP TABLE x'")
    assert _admit(no_migration, ["deployment_verification"])[0] == {}


def test_previous_comments_no_entra_por_la_puerta() -> None:
    assert _admit(_block("src/a.py"), ["previous_comments"]) == ({}, ["previous_comments"])


def test_learnings_entra_con_decisiones_o_extra_del_perfil() -> None:
    diff = _block("src/a.py")
    assert _admit(diff, ["learnings"], context_docs={"glossary": "C.md"})[0] == {}
    admitted, _ = _admit(diff, ["learnings"], context_docs={"decisions": ["docs/adr/"]})
    assert admitted["learnings"] == "el perfil declara context_docs.decisions"


def test_criterios_buscan_en_los_ancestros_y_entran_si_el_vcs_falla() -> None:
    diff = _block("src/app/Service.php")
    asked: list[str] = []

    def found_in_src(path: str) -> bool | None:
        asked.append(path)
        return path == "src/AGENTS.md"

    admitted, _ = _admit(diff, ["project_standards"], standards_probe=found_in_src)
    assert admitted["project_standards"] == "existe `src/AGENTS.md` en head"
    assert asked[0] == "CLAUDE.md"
    assert "src/app/CLAUDE.md" not in asked
    assert _admit(diff, ["project_standards"], standards_probe=lambda _p: False)[0] == {}
    admitted, _ = _admit(diff, ["project_standards"], standards_probe=lambda _p: None)
    assert "no pudo comprobar" in admitted["project_standards"]


def test_candidatos_de_criterios_de_la_raiz_hacia_dentro() -> None:
    candidates = standards_candidates(["a/b/c.py", "a/d.py"])
    dirs = list(dict.fromkeys(path.rpartition("/")[0] for path in candidates))
    assert dirs == ["", "a", "a/b"]


def test_los_candidatos_tienen_tope_de_directorios() -> None:
    # Un repo sin criterios no puede costar un `get_file` por directorio del diff.
    paths = [f"d{index}/sub/f.py" for index in range(30)]
    candidates = standards_candidates(paths)
    assert len(candidates) == STANDARDS_MAX_DIRS * len(STANDARDS_FILES)
    assert candidates[0] == "CLAUDE.md"


def test_la_sonda_decide_en_el_orden_de_los_candidatos() -> None:
    # Las sondas de un directorio van en paralelo, pero un fallo antes de un
    # acierto sigue diciendo «no pudo comprobar», como una a una.
    diff = _block("src/app/Service.php", "return 1;")

    def probe(path: str) -> bool | None:
        return None if path == "AGENTS.md" else path == "CODING_STANDARDS.md"

    admitted, _ = _admit(diff, ["project_standards"], standards_probe=probe)
    assert "no pudo comprobar" in admitted["project_standards"]


def test_un_diff_vacio_no_admite_a_nadie() -> None:
    result = admit(["correctness"], "")
    assert result.admitted == {}
    assert result.declined == ["correctness"]


def test_las_lineas_del_resumen_omiten_las_fijas() -> None:
    lines = persona_lines(
        {"correctness": "entra siempre", "testing": "hay ficheros de código"}, ["swift_ios"]
    )
    assert lines == [
        "Entró testing: hay ficheros de código.",
        "Con modelo y sin superficie en este cambio: swift_ios.",
    ]
    assert persona_lines(None, None) == []


def test_cada_declinada_lleva_su_motivo() -> None:
    # 077 D2: `select` tiene que saber por qué la puerta dijo que no.
    diff = _block("src/a.py", *["x = 1"] * 12)
    roles = [
        "correctness",
        "adversarial",
        "maintainability",
        "project_standards",
        "learnings",
        "swift_ios",
        "deployment_verification",
        "previous_comments",
    ]
    filtered, coverage = prioritize_diff(diff, merge_ignore_patterns(""))
    result = admit(roles, filtered, coverage, standards_probe=lambda _p: False)
    assert list(result.admitted) == ["correctness"]
    assert list(result.declined_reasons) == result.declined
    reasons = result.declined_reasons
    assert reasons["adversarial"] == "churn de 12 líneas en código, menos de 50"
    assert reasons["maintainability"].startswith("churn de 12 líneas en código, menos de 200")
    assert reasons["project_standards"] == "sin ficheros de criterios en `head`"
    assert "context_docs.decisions" in reasons["learnings"]
    assert reasons["swift_ios"] == "ningún fichero casa con sus patrones"
    assert reasons["deployment_verification"] == "ningún fichero es una migración"
    assert reasons["previous_comments"] == "la puerta no lee los hilos del PR"


def test_el_motivo_de_criterios_sin_sonda_y_con_perfil() -> None:
    diff = _block("README.md")
    filtered, coverage = prioritize_diff(diff, merge_ignore_patterns(""))
    result = admit(
        ["project_standards", "swift_ios", "testing"],
        filtered,
        coverage,
        surfaces={"swift_ios": ["ios/**"]},
    )
    reasons = result.declined_reasons
    assert "no hay VCS al que preguntar" in reasons["project_standards"]
    assert reasons["swift_ios"].endswith("tampoco casan los patrones del perfil")
    assert reasons["testing"] == "no hay ficheros de código ni de tests"


def test_un_diff_vacio_da_motivo() -> None:
    assert admit(["correctness"], "").declined_reasons == {
        "correctness": "el diff no tiene ficheros"
    }


def _floor(diff: str, **kwargs: object) -> str | None:
    filtered, coverage = prioritize_diff(diff, merge_ignore_patterns(""))
    return depth_floor(filtered, coverage, **kwargs)  # type: ignore[arg-type]


def _lines(count: int) -> list[str]:
    return [f"x{index} = {index}" for index in range(count)]


def test_el_suelo_cuenta_las_lineas_de_codigo_de_todos_los_ficheros() -> None:
    mitad = DEPTH_FLOOR_CHURN // 2
    justo = _block("src/a.py", *_lines(mitad)) + _block("src/b.py", *_lines(mitad))
    assert _floor(justo) == "suelo: 200 líneas de código"
    menos = _block("src/a.py", *_lines(mitad)) + _block("src/b.py", *_lines(mitad - 1))
    assert _floor(menos) is None


@pytest.mark.parametrize("path", ["tests/test_a.py", "docs/guia.md", "config/app.yaml"])
def test_el_suelo_no_cuenta_tests_ni_documentos_ni_configuracion(path: str) -> None:
    assert _floor(_block(path, *_lines(500))) is None


def test_una_migracion_es_suelo_aunque_tenga_una_linea() -> None:
    diff = _block("src/a.py", "x = 1") + _block("db/migrations/0007_saldo.py", "op.add()")
    assert _floor(diff) == "suelo: `db/migrations/0007_saldo.py` es una migración"


def test_una_migracion_declarada_en_el_perfil_tambien_es_suelo() -> None:
    diff = _block("esquema/0007.py", "op.add()")
    assert _floor(diff) is None
    surfaces = {"data_migration": ["esquema/**"]}
    assert _floor(diff, surfaces=surfaces) == "suelo: `esquema/0007.py` es una migración"


def test_el_test_y_el_documento_de_una_migracion_no_son_una_migracion() -> None:
    diff = _block("tests/migrations/test_saldo.py", "x") + _block("db/migrations/LEEME.md", "x")
    assert _floor(diff) is None


@pytest.mark.parametrize(
    "cuerpo",
    ["Binary files a/app/x.bin and b/app/x.bin differ\n", "GIT binary patch\nliteral 3\nKcmZQz\n"],
)
def test_un_binario_es_suelo_porque_no_se_puede_contar(cuerpo: str) -> None:
    diff = f"diff --git a/app/x.bin b/app/x.bin\nindex 1..2 100644\n{cuerpo}"
    assert _floor(diff) == "suelo: no se pueden contar los cambios de `app/x.bin`"


def test_una_imagen_de_la_documentacion_no_es_suelo() -> None:
    diff = (
        "diff --git a/docs/x.png b/docs/x.png\nindex 1..2 100644\n"
        "Binary files a/docs/x.png and b/docs/x.png differ\n"
    )
    assert _floor(diff) is None


def test_una_linea_de_codigo_que_habla_de_binarios_no_es_un_binario() -> None:
    assert _floor(_block("src/a.py", "Binary files a/x and b/x differ")) is None


def test_un_renombrado_sin_cambios_no_es_suelo() -> None:
    diff = (
        "diff --git a/src/a.py b/src/b.py\nsimilarity index 100%\n"
        "rename from src/a.py\nrename to src/b.py\n"
    )
    assert _floor(diff) is None


def test_un_fichero_sin_parche_es_suelo_salvo_que_sea_ruido() -> None:
    filtered, coverage = prioritize_diff(_block("src/a.py", "x"), merge_ignore_patterns(""))
    coverage.skipped["uv.lock"] = SkipReason.DEFERRED
    ignore = merge_ignore_patterns("")
    assert depth_floor(filtered, coverage, ignore=ignore) is None
    coverage.skipped["src/enorme.py"] = SkipReason.DEFERRED
    assert (
        depth_floor(filtered, coverage, ignore=ignore)
        == "suelo: no se pueden contar los cambios de `src/enorme.py`"
    )


def test_un_diff_vacio_no_tiene_suelo() -> None:
    assert _floor("") is None


@pytest.mark.parametrize(
    "path",
    [
        ".github/workflows/ci.yml",
        ".gitlab-ci.yml",
        "bitbucket-pipelines.yml",
        "ops/Jenkinsfile",
        ".circleci/config.yml",
    ],
)
def test_un_cambio_de_ci_se_reconoce_por_la_ruta(path: str) -> None:
    assert ci_change(_block("src/a.py", "x") + _block(path, "x")) == path
    assert ci_change(_block("src/ci.yml", "x")) is None
