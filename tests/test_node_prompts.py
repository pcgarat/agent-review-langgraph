"""Dial `node_prompts` (041): fábrica idéntica al texto histórico y validación."""

from pathlib import Path

from agent_review.adapters.claude_cli import review_prompt
from agent_review.node_prompts import (
    REVIEWER_INSTRUCTIONS,
    REVIEWER_SYSTEM,
    NodePromptError,
    assemble_cli,
    complete_node_prompts,
    factory_document,
    fill_max_findings,
    role_body,
    validate_node_prompts,
)
from agent_review.settings import Settings


def test_la_fabrica_del_revisor_no_anuncia_el_tope() -> None:
    assert "{max_findings}" not in REVIEWER_INSTRUCTIONS
    assert "Como maximo" not in REVIEWER_INSTRUCTIONS
    assert "linea anadida de este lote" in REVIEWER_INSTRUCTIONS
    assert '{"findings": [ ... ]}' in REVIEWER_INSTRUCTIONS
    # Un texto publicado que aún trae el marcador sigue sustituyéndose.
    filled = fill_max_findings("Como maximo {max_findings} hallazgos.", 10)
    assert filled == "Como maximo 10 hallazgos."
    assert REVIEWER_SYSTEM.startswith("Eres un revisor de codigo senior")


def test_cada_persona_tiene_su_lente_y_el_contrato() -> None:
    from agent_review.reviewer_prompts import PERSONA_ROLES

    document = factory_document()
    systems = [document[role]["system"] for role in PERSONA_ROLES]
    assert len(systems) == len(set(systems))
    for role in PERSONA_ROLES:
        assert document[role]["instructions"] == REVIEWER_INSTRUCTIONS
        assert document[role]["system"] != REVIEWER_SYSTEM
        assert set(document[role]) == {"system", "lens", "instructions"}
        lens = document[role]["lens"]
        # 048 D1: la lente no devuelve vacío antes de leer.
        assert '{"findings": []}' not in lens, role
        assert lens.strip() and lens not in document[role]["instructions"]


def test_el_prompt_de_claude_de_fabrica_es_la_linea_historica() -> None:
    assert review_prompt("abc123") == (
        "/ce-code-review mode:agent base:abc123 "
        "No uses un peer externo ni envíes el diff fuera de esta máquina."
    )
    assert assemble_cli("abc123", None) == review_prompt("abc123")


def test_claude_conserva_la_guarda_aunque_el_texto_publicado_no_la_traiga() -> None:
    text = assemble_cli("abc", "/ce-code-review mode:agent base:{base_sha} revisa solo tests")
    assert text.endswith("No uses un peer externo ni envíes el diff fuera de esta máquina.")
    assert "revisa solo tests" in text
    assert "abc" in text


def test_publicar_sin_los_campos_que_lee_el_parser_responde_error() -> None:
    document = factory_document()
    document["security"] = {
        "system": "mira la seguridad",
        "instructions": 'Devuelve {"findings": []} como máximo {max_findings}.',
        "lens": document["security"]["lens"],
    }
    try:
        validate_node_prompts(document)
    except NodePromptError as exc:
        assert "title" in str(exc)
    else:
        raise AssertionError("tenía que rechazar el prompt")


def test_publicar_sin_el_contrato_responde_error() -> None:
    document = factory_document()
    document["security"] = {
        "system": "mira la seguridad",
        "instructions": "describe los fallos en prosa",
        "lens": document["security"]["lens"],
    }
    try:
        validate_node_prompts(document)
    except NodePromptError as exc:
        assert "security" in str(exc)
        assert "findings" in str(exc)
    else:
        raise AssertionError("tenía que rechazar el prompt")


def test_un_rol_ausente_se_completa_con_la_fabrica_sin_pisar_lo_editado() -> None:
    seed = factory_document()
    custom = {"system": "mira solo la seguridad", "instructions": seed["security"]["instructions"]}
    completed = complete_node_prompts({"correctness": seed["correctness"], "security": custom})
    assert completed["security"]["system"] == custom["system"]
    assert completed["security"]["instructions"] == custom["instructions"]
    assert completed["security"]["lens"] == seed["security"]["lens"]
    assert completed["testing"] == seed["testing"]
    assert completed["cli"] == seed["cli"]
    assert validate_node_prompts(completed)["testing"]["system"] == seed["testing"]["system"]
    emptied = dict(seed["security"])
    emptied["lens"] = ""
    completed_empty = complete_node_prompts({"security": emptied})
    assert completed_empty["security"]["lens"] == seed["security"]["lens"]
    emptied_fixer = dict(seed["fixer"])
    emptied_fixer["persona"] = ""
    completed_fixer = complete_node_prompts({"fixer": emptied_fixer})
    assert completed_fixer["fixer"]["persona"] == ""
    try:
        validate_node_prompts(completed_fixer)
    except NodePromptError as exc:
        assert "persona" in str(exc)
    else:
        raise AssertionError("tenía que rechazar la persona vacía que pisó la fábrica")


def test_la_persona_de_fabrica_es_el_fichero_y_no_entra_en_el_sistema() -> None:
    from agent_review.node_prompts import DOCUMENT_ROLES
    from agent_review.persona_files import persona_texts

    document = factory_document()
    texts = persona_texts()
    assert "arch" not in texts
    for role in DOCUMENT_ROLES:
        assert document[role]["persona"] == texts[role]
        assert texts[role].strip()
    for role, heading in (
        ("verifier", "# Verificador"),
        ("fixer", "# Corrector"),
        ("cli", "# Claude"),
    ):
        assert document[role]["persona"].startswith(heading)
    document["fixer"]["persona"] = "Documento editado en la ficha."
    loaded = validate_node_prompts(document)
    assert loaded["fixer"]["system"] == factory_document()["fixer"]["system"]
    assert loaded["fixer"]["instructions"] == factory_document()["fixer"]["instructions"]
    assert loaded["fixer"]["persona"] == "Documento editado en la ficha."


def test_una_persona_ya_no_acepta_la_clave_persona() -> None:
    document = factory_document()
    document["security"]["persona"] = "Documento de la skill."
    try:
        validate_node_prompts(document)
    except NodePromptError as exc:
        assert "security" in str(exc)
        assert "persona" in str(exc)
    else:
        raise AssertionError("048 D5: la persona sale de las diecisiete personas")


def test_una_lente_vacia_o_demasiado_larga_no_se_publica() -> None:
    for value, needle in (("  ", "lens está vacío"), ("x" * 12_001, "12000")):
        document = factory_document()
        document["testing"]["lens"] = value
        try:
            validate_node_prompts(document)
        except NodePromptError as exc:
            assert needle in str(exc)
        else:
            raise AssertionError(f"tenía que rechazar la lente {value[:3]!r}")


def test_la_lente_publicada_es_la_que_monta_la_llamada() -> None:
    document = factory_document()
    document["security"]["lens"] = "Caza solo inyección SQL."
    body = role_body(validate_node_prompts(document), "security")
    assert body["lens"] == "Caza solo inyección SQL."
    assert "Caza solo inyección SQL." not in body["instructions"]


def test_una_persona_vacia_o_demasiado_larga_no_se_publica() -> None:
    document = factory_document()
    document["cli"]["persona"] = "   "
    try:
        validate_node_prompts(document)
    except NodePromptError as exc:
        assert "persona" in str(exc)
    else:
        raise AssertionError("tenía que rechazar la persona vacía")
    document = factory_document()
    document["fixer"]["persona"] = "x" * 32_001
    try:
        validate_node_prompts(document)
    except NodePromptError as exc:
        assert "32000" in str(exc)
    else:
        raise AssertionError("tenía que rechazar la persona larga")


def test_0011_siembra_la_persona_sin_pisar_el_prompt() -> None:
    from agent_review.migrations import NODE_PROMPTS_SEED, persona_briefs_document
    from agent_review.persona_files import persona_texts

    base = reviewer_roles_from_seed()
    before = base["fixer"]
    seeded = persona_briefs_document({"node_prompts": base})["node_prompts"]
    fixer = seeded["fixer"]
    assert isinstance(fixer, dict)
    assert fixer["system"] == before["system"]
    assert fixer["instructions"] == before["instructions"]
    assert fixer["persona"] == persona_texts()["fixer"]
    edited = persona_briefs_document(
        {"node_prompts": {"fixer": {**fixer, "persona": "texto del operador"}}}
    )["node_prompts"]["fixer"]
    assert isinstance(edited, dict)
    assert edited["persona"] == "texto del operador"
    assert edited["system"] == fixer["system"]
    assert "persona" not in NODE_PROMPTS_SEED["fixer"]


def reviewer_roles_from_seed() -> dict[str, object]:
    from agent_review.migrations import NODE_PROMPTS_SEED, reviewer_roles_document

    document = reviewer_roles_document({"node_prompts": NODE_PROMPTS_SEED})
    prompts = document["node_prompts"]
    assert isinstance(prompts, dict)
    return prompts


def test_0011_no_inventa_un_rol_ni_rellena_uno_que_no_es_objeto() -> None:
    from agent_review.migrations import persona_briefs_document

    seeded = persona_briefs_document(
        {
            "node_prompts": {
                "fixer": "no-es-objeto",
                "cli": {"instructions": "revisa {base_sha} con /ce-code-review"},
            }
        }
    )["node_prompts"]
    assert isinstance(seeded, dict)
    assert seeded["fixer"] == "no-es-objeto"
    assert "correctness" not in seeded
    cli = seeded["cli"]
    assert isinstance(cli, dict)
    assert cli["instructions"] == "revisa {base_sha} con /ce-code-review"
    assert str(cli["persona"]).startswith("# Claude")


def test_montar_sin_persona_rellena_el_fichero_y_no_lo_manda() -> None:
    seed = factory_document()
    marked = factory_document()
    marked["verifier"]["persona"] = "ESTA FRASE NO VIAJA"
    mounted = role_body(marked, "verifier")
    assert mounted["system"] == seed["verifier"]["system"]
    assert mounted["instructions"] == seed["verifier"]["instructions"]
    assert "ESTA FRASE NO VIAJA" not in mounted["system"]
    assert "ESTA FRASE NO VIAJA" not in mounted["instructions"]

    legacy = {
        role: {key: value for key, value in body.items() if key != "persona"}
        for role, body in seed.items()
    }
    verifier = role_body(legacy, "verifier")
    assert verifier["system"] == legacy["verifier"]["system"]
    assert verifier["instructions"] == legacy["verifier"]["instructions"]
    assert verifier["persona"] == seed["verifier"]["persona"]
    blank = dict(seed["cli"])
    blank["persona"] = "   "
    cli = role_body({"cli": blank}, "cli")
    assert cli["persona"] == seed["cli"]["persona"]
    line = assemble_cli("deadbeef", cli["instructions"])
    assert seed["cli"]["persona"] not in line
    try:
        validate_node_prompts(legacy)
    except NodePromptError as exc:
        assert "persona" in str(exc)
    else:
        raise AssertionError("publicar un documento de antes de 0011 sigue siendo inválido")


def test_los_fallbacks_de_persona_leen_el_candidato_que_existe(tmp_path: Path) -> None:
    from agent_review.persona_files import _owned_path, _skill_dir

    empty = tmp_path / "vacio"
    empty.mkdir()
    second = tmp_path / "ce-personas"
    second.mkdir()
    (second / "correctness-reviewer.md").write_text("# Corrección\n", encoding="utf-8")
    assert _skill_dir((empty, second)) == second
    try:
        _skill_dir((empty,))
    except FileNotFoundError as exc:
        assert "documentos de persona" in str(exc)
    else:
        raise AssertionError("tenía que fallar si ningún candidato tiene la skill")

    missing = tmp_path / "no-esta.md"
    image = tmp_path / "arch.md"
    image.write_text("# Arquitectura\n", encoding="utf-8")
    assert _owned_path("arch", bundled=missing, image=image) == image
    try:
        _owned_path("arch", bundled=missing, image=tmp_path / "tampoco.md")
    except FileNotFoundError as exc:
        assert "arch" in str(exc)
    else:
        raise AssertionError("tenía que fallar si no está el documento del rol")


def test_el_valor_de_fabrica_de_settings_es_el_documento_valido() -> None:
    settings = Settings(_env_file=None)
    assert validate_node_prompts(settings.node_prompts) == factory_document()


def test_una_persona_de_antes_de_0015_se_convierte_al_montarla() -> None:
    from agent_review.migrations import NODE_PROMPTS_SEED

    old = dict(NODE_PROMPTS_SEED["testing"])
    old["persona"] = "# Testing de la skill"
    body = role_body({"testing": old}, "testing")
    assert body["instructions"] == REVIEWER_INSTRUCTIONS
    assert body["lens"] == factory_document()["testing"]["lens"]
    assert "persona" not in body


def test_upgrade_conserva_la_lente_editada_y_avisa_si_no_hay_contrato() -> None:
    from agent_review.node_prompts import upgrade_persona_body

    edited = {"system": "s", "instructions": f"Caza solo X.\n{REVIEWER_INSTRUCTIONS}"}
    body, clean = upgrade_persona_body("correctness", edited)
    assert clean
    assert body["lens"] == "Caza solo X."
    assert body["instructions"] == REVIEWER_INSTRUCTIONS
    loose = {"system": "s", "instructions": 'Devuelve {"findings": []} {max_findings}'}
    body, clean = upgrade_persona_body("correctness", loose)
    assert not clean
    assert body["instructions"] == loose["instructions"]
    assert body["lens"] == factory_document()["correctness"]["lens"]
