"""Dial `node_prompts` (041): fábrica idéntica al texto histórico y validación."""

from agent_review.adapters.claude_cli import review_prompt
from agent_review.node_prompts import (
    REVIEWER_INSTRUCTIONS,
    REVIEWER_SYSTEM,
    NodePromptError,
    assemble_cli,
    complete_node_prompts,
    factory_document,
    fill_max_findings,
    validate_node_prompts,
)
from agent_review.settings import Settings


def test_la_fabrica_del_revisor_sustituye_el_tope_sin_tocar_el_esquema() -> None:
    filled = fill_max_findings(REVIEWER_INSTRUCTIONS, 10)
    assert "Como maximo 10 hallazgos." in filled
    assert "{max_findings}" not in filled
    assert '{"findings": [ ... ]}' in filled
    assert REVIEWER_SYSTEM.startswith("Eres un revisor de codigo senior")


def test_cada_persona_tiene_su_lente_y_el_contrato() -> None:
    from agent_review.reviewer_prompts import PERSONA_ROLES

    document = factory_document()
    systems = [document[role]["system"] for role in PERSONA_ROLES]
    assert len(systems) == len(set(systems))
    for role in PERSONA_ROLES:
        instructions = document[role]["instructions"]
        assert "{max_findings}" in instructions
        assert '"findings"' in instructions
        assert document[role]["system"] != REVIEWER_SYSTEM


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
        "persona": document["security"]["persona"],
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
        "persona": document["security"]["persona"],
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
    assert completed["security"]["persona"] == seed["security"]["persona"]
    assert completed["testing"] == seed["testing"]
    assert completed["cli"] == seed["cli"]
    assert validate_node_prompts(completed)["testing"]["system"] == seed["testing"]["system"]


def test_la_persona_de_fabrica_es_el_fichero_y_no_entra_en_el_sistema() -> None:
    from agent_review.persona_files import persona_texts

    document = factory_document()
    texts = persona_texts()
    assert set(texts) == set(document)
    for role, text in texts.items():
        assert document[role]["persona"] == text
        assert text.strip()
    for role, heading in (
        ("arch", "# Arquitectura"),
        ("verifier", "# Verificador"),
        ("fixer", "# Corrector"),
        ("cli", "# Claude"),
    ):
        assert document[role]["persona"].startswith(heading)
    document["security"]["persona"] = "Documento editado en la ficha."
    loaded = validate_node_prompts(document)
    assert loaded["security"]["system"] == factory_document()["security"]["system"]
    assert loaded["security"]["instructions"] == factory_document()["security"]["instructions"]
    assert loaded["security"]["persona"] == "Documento editado en la ficha."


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
    document["arch"]["persona"] = "x" * 32_001
    try:
        validate_node_prompts(document)
    except NodePromptError as exc:
        assert "32000" in str(exc)
    else:
        raise AssertionError("tenía que rechazar la persona larga")


def test_0011_siembra_la_persona_sin_pisar_el_prompt() -> None:
    from agent_review.migrations import NODE_PROMPTS_SEED, persona_briefs_document

    base = reviewer_roles_from_seed()
    before = base["fixer"]
    seeded = persona_briefs_document({"node_prompts": base})["node_prompts"]
    fixer = seeded["fixer"]
    assert isinstance(fixer, dict)
    assert fixer["system"] == before["system"]
    assert fixer["instructions"] == before["instructions"]
    assert str(fixer["persona"]).startswith("# Corrector")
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


def test_el_valor_de_fabrica_de_settings_es_el_documento_valido() -> None:
    settings = Settings(_env_file=None)
    assert validate_node_prompts(settings.node_prompts) == factory_document()
