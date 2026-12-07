from __future__ import annotations

import pytest

from agent_review.adapters.budget_memory import InMemoryBudget
from agent_review.adapters.llm_fixer import FixBudgetExceeded, FixNotProposed, LlmFixer
from agent_review.domain.models import (
    AutofixClass,
    CommandResult,
    Finding,
    FixResult,
    FixStatus,
    Owner,
    Severity,
)
from agent_review.errors import TransientError
from agent_review.ports.llm import LlmReply


class _Llm:
    def __init__(
        self,
        reply: str,
        *,
        raises: Exception | None = None,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
    ) -> None:
        self.reply = reply
        self._raises = raises
        self._prompt_tokens = prompt_tokens
        self._completion_tokens = completion_tokens
        self.calls: list[str] = []

    def complete(
        self,
        *,
        system: str,
        prompt: str,
        max_tokens: int,
        json_mode=None,
        response_schema=None,
    ) -> LlmReply:
        del system, max_tokens, json_mode, response_schema
        self.calls.append(prompt)
        if self._raises is not None:
            raise self._raises
        return LlmReply(
            text=self.reply,
            prompt_tokens=self._prompt_tokens,
            completion_tokens=self._completion_tokens,
        )


_FINDING = Finding(
    id="f1",
    title="Import sin usar",
    severity=Severity.P2,
    file="src/Foo.php",
    line=2,
    why_it_matters="Ruido",
    autofix_class=AutofixClass.GATED_AUTO,
    owner=Owner.HUMAN,
    failure_scenario="escenario de prueba",
    confidence=75,
    evidence=["src/Foo.php:2 +use App\\Bar;"],
    suggested_fix="Quita el import",
)
_SOURCE = "<?php\nuse App\\Baz;\nfunction foo() {\n"


def test_propone_un_parche_desde_el_json_del_modelo() -> None:
    llm = _Llm('{"start_line": 2, "end_line": 2, "replacement": "use App\\\\Bar;"}')
    fixer = LlmFixer(llm=llm)
    patch = fixer.propose(_FINDING, source=_SOURCE, previous=None)
    assert patch.file == "src/Foo.php"
    assert patch.start_line == patch.end_line == 2
    assert "-use App\\Baz;" in patch.diff
    assert "+use App\\Bar;" in patch.diff
    # La pista de la persona viaja en el prompt.
    assert "Quita el import" in llm.calls[0]


def test_el_segundo_intento_recibe_el_stderr_del_primero() -> None:
    llm = _Llm('{"start_line": 2, "end_line": 2, "replacement": "x;"}')
    fixer = LlmFixer(llm=llm)
    previous = FixResult(
        finding_id="f1",
        status=FixStatus.FAILED,
        attempts=1,
        checks=[
            CommandResult(
                recipe="typecheck",
                argv=["make", "stan"],
                exit_code=1,
                duration_s=1.0,
                stderr_tail="Fatal error: no such class",
            )
        ],
        reason="typecheck fallo (exit 1)",
    )
    fixer.propose(_FINDING, source=_SOURCE, previous=previous)
    prompt = llm.calls[0]
    assert "INTENTO ANTERIOR FALLIDO" in prompt
    assert "no such class" in prompt


def test_respuesta_sin_rango_valido_no_produce_parche() -> None:
    fixer = LlmFixer(llm=_Llm('{"start_line": 0}'))
    with pytest.raises(FixNotProposed):
        fixer.propose(_FINDING, source=_SOURCE, previous=None)


def test_rango_mas_grande_que_el_tope_no_produce_parche() -> None:
    fixer = LlmFixer(llm=_Llm('{"start_line": 1, "end_line": 40, "replacement": "x"}'))
    with pytest.raises(FixNotProposed):
        fixer.propose(_FINDING, source=_SOURCE, previous=None)


def test_salida_no_json_no_produce_parche() -> None:
    fixer = LlmFixer(llm=_Llm("no soy json"))
    with pytest.raises(FixNotProposed):
        fixer.propose(_FINDING, source=_SOURCE, previous=None)


def test_presupuesto_agotado_no_llama_al_modelo() -> None:
    llm = _Llm('{"start_line": 2, "end_line": 2, "replacement": "x;"}')
    fixer = LlmFixer(llm=llm, budget=InMemoryBudget(total=1))
    with pytest.raises(FixBudgetExceeded):
        fixer.propose(_FINDING, source=_SOURCE, previous=None, review_key="r:1")
    assert llm.calls == []


def test_el_fixer_usa_su_propio_contador() -> None:
    # B11: el fix gasta contra **su** clave, distinta de la de la review. El
    # adaptador del worker la construye con el prefijo `budget:fix` (build_fixer);
    # aqui se comprueba que quien cobra es el contador del fix, no el de la review.
    llm = _Llm(
        '{"start_line": 2, "end_line": 2, "replacement": "use App\\\\Bar;"}',
        prompt_tokens=100,
        completion_tokens=20,
    )
    fix = InMemoryBudget(total=500_000)
    review = InMemoryBudget(total=500_000)
    fixer = LlmFixer(llm=llm, budget=fix)
    fixer.propose(_FINDING, source=_SOURCE, previous=None, review_key="r:1")
    assert fix.spent("r:1") == 120, "el fix cobra su gasto real en su contador"
    assert review.remaining("r:1") == 500_000, "el contador de la review no se toca"


def test_un_fallo_transitorio_devuelve_la_reserva_del_fix() -> None:
    # B8: sin la devolucion, el reintento del nodo reservaria dos veces.
    llm = _Llm("", raises=TransientError("boom"))
    budget = InMemoryBudget(total=500_000)
    fixer = LlmFixer(llm=llm, budget=budget)
    with pytest.raises(TransientError):
        fixer.propose(_FINDING, source=_SOURCE, previous=None, review_key="r:1")
    assert budget.reserved("r:1") == 0


# --- 048 D7: ventana numerada ------------------------------------------------------


def test_la_ultima_linea_de_un_fichero_grande_llega_numerada_en_la_ventana() -> None:
    from agent_review.adapters.llm_fixer import fix_window

    lines = [f"$x{index} = {index}; // {'relleno ' * 8}" for index in range(1, 1501)]
    source = "<?php\n" + "\n".join(lines) + "\n"
    assert len(source) > 60_000
    last = len(source.splitlines())
    finding = _FINDING.model_copy(update={"line": last})
    llm = _Llm('{"start_line": 0}')
    with pytest.raises(FixNotProposed):
        LlmFixer(llm=llm, window_lines=400).propose(finding, source=source, previous=None)
    prompt = llm.calls[0]
    assert "CONTENIDO DEL FICHERO" not in prompt
    assert f"VENTANA (lineas {last - 399}-{last} de {last})" in prompt
    assert f"{last:>6} $x1500 = 1500;" in prompt
    window = fix_window(source, last, 400)
    assert (window.start, window.end) == (last - 399, last)
    assert len(window.text) <= 60_000 + 400 * 8


def test_cerca_del_principio_la_ventana_se_desplaza_y_no_encoge() -> None:
    from agent_review.adapters.llm_fixer import fix_window

    source = "\n".join(f"linea {index}" for index in range(1, 1001))
    window = fix_window(source, 3, 400)
    assert (window.start, window.end) == (1, 400)
    assert window.text.splitlines()[0] == "     1 linea 1"
    middle = fix_window(source, 500, 400)
    assert (middle.start, middle.end) == (300, 699)


def test_una_linea_que_no_cabe_se_corta_y_se_anuncia() -> None:
    from agent_review.adapters.llm_fixer import fix_window

    source = "corta\n" + "x" * 100_000 + "\nfin\n"
    window = fix_window(source, 2, 400)
    assert "línea cortada: 100000 caracteres" in window.text
    assert len(window.text) < 61_000


def test_una_ventana_que_cabe_no_corta_ninguna_linea() -> None:
    # 500 líneas con una de 200 caracteres: lejos del tope, nada se corta.
    from agent_review.adapters.llm_fixer import fix_window

    lines = [f"linea {index}" for index in range(1, 501)]
    lines[249] = "x" * 200
    window = fix_window("\n".join(lines) + "\n", 250, 400)
    assert "línea cortada" not in window.text
    assert "x" * 200 in window.text
    assert window.cut_lines == frozenset()


def test_solo_se_cortan_las_lineas_mas_largas() -> None:
    from agent_review.adapters.llm_fixer import fix_window

    lines = ["y" * 100 for _ in range(300)] + ["z" * 50_000]
    window = fix_window("\n".join(lines) + "\n", 1, 400)
    assert window.cut_lines == frozenset({301})
    assert window.text.count("y" * 100) == 300
    assert len(window.text) <= 60_000 + 301 * 8


def test_un_rango_sobre_una_linea_cortada_no_es_un_parche() -> None:
    source = "corta\n" + "x" * 100_000 + "\nfin\n"
    finding = _FINDING.model_copy(update={"line": 2})
    llm = _Llm('{"start_line": 2, "end_line": 2, "replacement": "x"}')
    with pytest.raises(FixNotProposed, match="cortada"):
        LlmFixer(llm=llm).propose(finding, source=source, previous=None)


def test_un_rango_fuera_de_la_ventana_no_es_un_parche() -> None:
    source = "\n".join(f"linea {index}" for index in range(1, 1001)) + "\n"
    finding = _FINDING.model_copy(update={"line": 900})
    llm = _Llm('{"start_line": 10, "end_line": 10, "replacement": "nada"}')
    with pytest.raises(FixNotProposed, match="fuera de la ventana"):
        LlmFixer(llm=llm, window_lines=100).propose(finding, source=source, previous=None)


def test_un_fichero_que_no_cabe_lleva_su_outline() -> None:
    source = "\n".join([f"def f{index}():\n    return {index}\n" for index in range(1, 400)])
    finding = _FINDING.model_copy(update={"file": "src/mod.py", "line": 700})
    llm = _Llm('{"start_line": 0}')
    with pytest.raises(FixNotProposed):
        LlmFixer(llm=llm, window_lines=50).propose(finding, source=source, previous=None)
    assert "OUTLINE" in llm.calls[0]
    small = _Llm('{"start_line": 0}')
    with pytest.raises(FixNotProposed):
        LlmFixer(llm=small).propose(_FINDING, source=_SOURCE, previous=None)
    assert "OUTLINE" not in small.calls[0]
