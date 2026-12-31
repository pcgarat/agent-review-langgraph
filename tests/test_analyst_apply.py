"""Lo que se aplica sin una persona, lo que lo impide y cómo se deshace (090 AN16–AN18)."""

from __future__ import annotations

import copy
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

import pytest

from agent_review.analyst import autonomy
from agent_review.analyst.apply import AutoApplier, UndoRefused, undo
from agent_review.analyst.autonomy import APPLY, APPLY_ALL, PROPOSE
from agent_review.analyst.model import (
    AnalystError,
    AnalystSession,
    GuardResult,
    SessionRequest,
)
from agent_review.analyst.ports import Applier
from agent_review.analyst.verdict import BETTER, UNCLEAR, GroupScore, Verdict
from agent_review.config_store import ConfigReadError, MemoryConfigStore, Publication
from agent_review.panel_config import catalog, factory_values
from agent_review.settings import Settings

_YAML = "tests/eval/candidatas/mejor.yaml"
_DIAL = "llm_max_findings"


def _grupo(cases: int, **otros: Any) -> GroupScore:
    base = GroupScore(
        BETTER, cases=cases, labels=20, current={"trampas": 3.0}, candidate={"trampas": 2.0}
    )
    return replace(base, **otros)


class Mundo:
    """Una sesión que cumple todo lo de D9. Cada test quita una cosa."""

    def __init__(self) -> None:
        self.settings = Settings(_env_file=None)
        self.config = MemoryConfigStore()
        self.moved = False
        self.merge_error = ""
        self.merged: list[str] = []
        self.files: tuple[str, ...] = (_YAML,)
        self.level = APPLY
        self.proposal: dict[str, Any] = {"name": "mejor", "diales": {_DIAL: 7}}
        self.verdict = Verdict(BETTER, seen=_grupo(7), held=_grupo(5), deployed=True)
        self.publicar(**factory_values(), actor="siembra")
        # Con esta revisión midió el `juez`.
        self.medida: int | None = self.publicar(analyst_autonomy=APPLY_ALL)

    def publicar(self, *, actor: str = "ana", **values: object) -> int:
        current = self.config.read()
        done = self.config.publish(
            expected=current.revision, overrides=copy.deepcopy(values), actor=actor
        )
        return done.revision

    # Publisher
    def ready(self) -> str:
        return ""

    def publish(self, session: AnalystSession, **_kw: Any) -> str:
        raise AssertionError("el PR ya está abierto")

    def auto_merge(self, session: AnalystSession, *, secrets: Sequence[str]) -> None:
        if self.merge_error:
            raise AnalystError(self.merge_error)
        self.merged.append(session.id)

    def sesion(self) -> AnalystSession:
        request = SessionRequest(max_calls=1, timeout_s=1.0, autonomy=self.level)
        session = AnalystSession("an-0123abcd", request, base_sha="a" * 40, pr_url="https://x/1")
        session.verdict = replace(
            self.verdict, proposal=self.proposal, config_revision=self.medida
        ).to_dict()
        return session

    def aplica(self, session: AnalystSession | None = None) -> dict[str, Any]:
        applier = AutoApplier(
            config=lambda: self.config,
            settings=self.settings,
            moved=lambda _sha: self.moved,
            publisher=self,
        )
        assert isinstance(applier, Applier)
        target = session or self.sesion()
        target.applied = applier.apply(target, GuardResult(files=self.files), [])
        return target.applied

    def dial(self, name: str) -> Any:
        return self.config.read().overrides[name]


@pytest.fixture
def mundo() -> Mundo:
    return Mundo()


def _nada_aplicado(mundo: Mundo, revision: int, motivo: str) -> None:
    applied = mundo.aplica()
    assert any(motivo in item for item in applied["missing"]), applied
    assert (applied["revision"], applied["auto_merge"], mundo.merged) == (0, False, [])
    assert mundo.config.read().revision == revision


# --- Publicar -------------------------------------------------------------------


def test_aplica_publica_solo_lo_que_cambia_con_la_sesion_como_autora(mundo: Mundo) -> None:
    antes = mundo.config.read()
    applied = mundo.aplica()
    ahora = mundo.config.read()
    assert applied == {
        "level": APPLY,
        "revision": antes.revision + 1,
        "changed": [_DIAL],
        "auto_merge": False,
        "missing": [],
    }
    assert ahora.actor == "analista an-0123abcd"
    assert ahora.overrides == {**antes.overrides, _DIAL: 7}
    # Con `aplica`, el PR lo acepta una persona.
    assert mundo.merged == []


def test_una_guia_no_toca_las_demas(mundo: Mundo) -> None:
    guias = copy.deepcopy(mundo.dial("node_prompts"))
    mundo.proposal = {"guias": {"correctness": {"guide": "Mira los límites."}}}
    assert mundo.aplica()["changed"] == ["node_prompts"]
    guias["correctness"]["guide"] = "Mira los límites."
    assert mundo.dial("node_prompts") == guias


def test_de_fabrica_no_aplica_nada_ni_lee_la_configuracion(mundo: Mundo) -> None:
    assert Settings.model_fields["analyst_autonomy"].default == PROPOSE
    mundo.level = PROPOSE
    mundo.config = None  # type: ignore[assignment]
    assert mundo.aplica() == {}


def test_bajar_el_dial_frena_a_la_sesion_en_marcha(mundo: Mundo) -> None:
    mundo.level = APPLY_ALL
    revision = mundo.publicar(analyst_autonomy=PROPOSE)
    _nada_aplicado(mundo, revision, "bajó la autonomía")


def test_subir_el_dial_no_alcanza_a_la_sesion_en_marcha(mundo: Mundo) -> None:
    mundo.level = APPLY
    assert mundo.dial("analyst_autonomy") == APPLY_ALL
    assert mundo.aplica()["level"] == APPLY
    assert mundo.merged == []


# --- Una condición de D9 cada vez -------------------------------------------------


@pytest.mark.parametrize(
    ("cambio", "motivo"),
    [
        ({"verdict": UNCLEAR}, "no confirma"),
        ({"held": None}, "no confirma"),
        ({"seen": None}, "no confirma"),
        ({"seen": _grupo(7, verdict=UNCLEAR)}, "vistos no hay"),
        ({"held": _grupo(5, verdict=UNCLEAR)}, "apartados no hay"),
        ({"held": _grupo(4)}, "hacen falta 5 casos apartados y hay 4"),
        ({"seen": _grupo(7, candidate={"trampas": 3.1})}, "vistos publica más trampas"),
        ({"held": _grupo(5, candidate={"trampas": 3.1})}, "apartados publica más trampas"),
        ({"held": _grupo(5, candidate={})}, "apartados publica más trampas"),
        ({"deployed": False}, "versión desplegada"),
    ],
)
def test_sin_una_condicion_se_queda_en_propuesta(
    mundo: Mundo, cambio: dict[str, Any], motivo: str
) -> None:
    mundo.level = APPLY_ALL
    mundo.verdict = replace(mundo.verdict, **cambio)
    _nada_aplicado(mundo, mundo.config.read().revision, motivo)


def test_si_main_ha_cambiado_no_se_aplica(mundo: Mundo) -> None:
    mundo.level, mundo.moved = APPLY_ALL, True
    _nada_aplicado(mundo, mundo.config.read().revision, "main ha cambiado")


def test_si_lo_publicado_cambia_desde_la_medida_no_se_aplica(mundo: Mundo) -> None:
    revision = mundo.publicar(verifier_max_findings=3)
    _nada_aplicado(mundo, revision, "desde la medida: verifier_max_findings")


def test_tampoco_se_acepta_codigo_medido_con_otra_configuracion(mundo: Mundo) -> None:
    mundo.level, mundo.proposal = APPLY_ALL, {}
    mundo.files = ("src/agent_review/scope.py",)
    revision = mundo.publicar(verifier_max_findings=3)
    _nada_aplicado(mundo, revision, "desde la medida: verifier_max_findings")


def test_tener_ajustes_propios_no_impide_aplicar(mundo: Mundo) -> None:
    """Lo que cuenta es lo que se midió, no la fábrica."""
    mundo.medida = mundo.publicar(verifier_max_findings=3)
    assert mundo.aplica()["changed"] == [_DIAL]
    assert mundo.dial("verifier_max_findings") == 3


@pytest.mark.parametrize(
    ("medida", "motivo"), [(None, "no consta"), (999, "ya no está en el historial")]
)
def test_sin_saber_con_que_se_midio_no_se_aplica(
    mundo: Mundo, medida: int | None, motivo: str
) -> None:
    mundo.medida = medida
    _nada_aplicado(mundo, mundo.config.read().revision, motivo)


def test_lo_que_el_juez_no_lee_no_impide_aplicar(mundo: Mundo) -> None:
    prompts = copy.deepcopy(mundo.dial("node_prompts"))
    prompts["fixer"]["instructions"] += "\nSé breve."
    mundo.publicar(panel_public_url="https://panel.example", node_prompts=prompts)
    applied = mundo.aplica()
    assert applied["revision"], applied


def test_si_la_propuesta_iguala_la_diferencia_se_aplica(mundo: Mundo) -> None:
    """Lo publicado se aparta justo en el dial que la candidata cambia: queda lo medido."""
    mundo.publicar(**{_DIAL: 3})
    assert mundo.aplica()["changed"] == [_DIAL]


@pytest.mark.parametrize(
    "diales",
    [
        {"analyst_autonomy": APPLY_ALL},
        {"analyst_daily_max_calls": 50_000},
        {"max_autonomy": "fix_auto"},
        {"review_engine": "claude"},
        {"llm_model_fixer": "deepseek-v4-flash"},
        {"verifier_max_concurrent": 9},
    ],
)
def test_un_dial_de_permisos_o_sin_medir_no_se_publica_solo(
    mundo: Mundo, diales: dict[str, Any]
) -> None:
    mundo.proposal = {"diales": {_DIAL: 7, **diales}}
    _nada_aplicado(mundo, mundo.config.read().revision, next(iter(diales)))


def test_cada_dial_de_afinado_esta_clasificado() -> None:
    """Un dial nuevo en estas secciones entra en la medida o se declara fuera de ella."""
    names = {item.name for item in catalog()}
    assert names >= autonomy.UNMEASURED_DIALS
    assert not autonomy.measured_dials() & autonomy.UNMEASURED_DIALS
    fuera = {
        item.name
        for item in catalog()
        if item.section not in autonomy._TUNING_SECTIONS and item.name in autonomy.measured_dials()
    }
    assert fuera == set()
    assert not any(name.startswith("analyst_") for name in autonomy.measured_dials())


def test_un_reparto_que_el_panel_rechaza_no_se_publica(mundo: Mundo) -> None:
    mundo.publicar(review_engine="llm")
    mundo.proposal = {"modelos": {"correctness": mundo.dial("llm_model_verifier")}}
    _nada_aplicado(mundo, mundo.config.read().revision, "no vale")


def test_otra_publicacion_a_la_vez_gana(mundo: Mundo) -> None:
    class Carrera(MemoryConfigStore):
        def publish(self, *, expected: int, **kw: Any) -> Publication:
            if kw["actor"].startswith("analista"):
                super().publish(expected=expected, overrides={"log_level": "DEBUG"}, actor="ana")
            return super().publish(expected=expected, **kw)

    valores = mundo.config.read().overrides
    mundo.config = Carrera()
    mundo.medida = mundo.publicar(**valores)
    applied = mundo.aplica()
    assert "a la vez" in applied["missing"][0] and applied["revision"] == 0
    assert mundo.config.read().actor == "ana"


def test_sin_base_no_se_aplica_y_lo_dice(mundo: Mundo) -> None:
    class Caida(MemoryConfigStore):
        def read(self) -> Publication:
            raise ConfigReadError("postgresql://u:clave@base")

    mundo.config = Caida()
    applied = mundo.aplica()
    assert applied["missing"] == ["no se pudo leer la configuración publicada"]


# --- Código -----------------------------------------------------------------------


def test_aplica_deja_el_codigo_a_una_persona(mundo: Mundo) -> None:
    mundo.proposal, mundo.files = {}, ("src/agent_review/graph.py",)
    _nada_aplicado(mundo, mundo.config.read().revision, "cambia código")


def test_aplica_todo_acepta_el_codigo(mundo: Mundo) -> None:
    mundo.level, mundo.proposal = APPLY_ALL, {}
    mundo.files = ("src/agent_review/graph.py", "tests/test_graph.py", "docs/arquitectura.md")
    applied = mundo.aplica()
    assert (applied["auto_merge"], applied["missing"]) == (True, [])
    assert mundo.merged == ["an-0123abcd"]


def test_aplica_todo_con_ajustes_publica_y_acepta(mundo: Mundo) -> None:
    mundo.level = APPLY_ALL
    applied = mundo.aplica()
    assert applied["revision"] and applied["auto_merge"]


def test_codigo_y_ajustes_juntos_no_se_aplican(mundo: Mundo) -> None:
    """Cada mitad por su lado es algo que nadie ha medido."""
    mundo.level, mundo.files = APPLY_ALL, (_YAML, "src/agent_review/graph.py")
    _nada_aplicado(mundo, mundo.config.read().revision, "mezcla código y ajustes")


@pytest.mark.parametrize(
    ("path", "motivo"),
    [
        ("escritorio/package.json", "dependencias"),
        ("escritorio/package-lock.json", "dependencias"),
        ("pyproject.toml", "dependencias"),
        ("uv.lock", "dependencias"),
        ("Dockerfile", "dependencias"),
        ("scripts/up.py", "dependencias"),
        ("src/agent_review/analyst/autonomy.py", "dependencias"),
        ("src/agent_review/settings.py", "permisos"),
        ("src/agent_review/panel_config.py", "permisos"),
        ("src/agent_review/migrations.py", "permisos"),
        ("src/agent_review/web/auth.py", "permisos"),
        ("SRC/agent_review/Settings.py", "permisos"),
    ],
)
def test_lo_que_nunca_se_acepta_solo(mundo: Mundo, path: str, motivo: str) -> None:
    mundo.level, mundo.proposal = APPLY_ALL, {}
    mundo.files = ("src/agent_review/graph.py", path)
    _nada_aplicado(mundo, mundo.config.read().revision, motivo)


def test_si_github_no_deja_los_ajustes_siguen_publicados(mundo: Mundo) -> None:
    mundo.level, mundo.merge_error = APPLY_ALL, "main no exige el CI en verde"
    applied = mundo.aplica()
    assert applied["revision"] and not applied["auto_merge"]
    assert applied["missing"] == ["main no exige el CI en verde"]


# --- Deshacer ---------------------------------------------------------------------


def _deshace(mundo: Mundo, session: AnalystSession) -> Publication:
    return undo(mundo.config, mundo.settings, session, actor="ana")


def test_deshacer_restaura_el_valor_y_conserva_lo_posterior(mundo: Mundo) -> None:
    antes = mundo.config.read().overrides
    session = mundo.sesion()
    mundo.aplica(session)
    mundo.publicar(log_level="DEBUG")
    done = _deshace(mundo, session)
    assert done.actor == "ana"
    assert mundo.config.read().overrides == {**antes, "log_level": "DEBUG"}


def test_deshacer_una_guia_conserva_las_que_otro_cambio(mundo: Mundo) -> None:
    fabrica = mundo.dial("node_prompts")["correctness"]["guide"]
    mundo.proposal = {"guias": {"correctness": {"guide": "Nueva."}}}
    session = mundo.sesion()
    mundo.aplica(session)
    prompts = copy.deepcopy(mundo.dial("node_prompts"))
    prompts["security"]["guide"] = "De una persona."
    mundo.publicar(node_prompts=prompts)
    _deshace(mundo, session)
    assert mundo.dial("node_prompts")["correctness"]["guide"] == fabrica
    assert mundo.dial("node_prompts")["security"]["guide"] == "De una persona."


def test_deshacer_no_pisa_a_quien_toco_lo_mismo(mundo: Mundo) -> None:
    session = mundo.sesion()
    mundo.aplica(session)
    revision = mundo.publicar(**{_DIAL: 9})
    with pytest.raises(UndoRefused, match=_DIAL):
        _deshace(mundo, session)
    assert mundo.config.read().revision == revision


def test_deshacer_una_guia_que_otro_reescribio_se_rechaza(mundo: Mundo) -> None:
    mundo.proposal = {"guias": {"correctness": {"guide": "Nueva."}}}
    session = mundo.sesion()
    mundo.aplica(session)
    prompts = copy.deepcopy(mundo.dial("node_prompts"))
    prompts["correctness"]["guide"] = "De una persona."
    mundo.publicar(node_prompts=prompts)
    with pytest.raises(UndoRefused, match="node_prompts"):
        _deshace(mundo, session)


def test_un_dial_que_no_estaba_publicado_vuelve_a_la_fabrica(mundo: Mundo) -> None:
    valores = mundo.config.read().overrides
    valores.pop(_DIAL)
    mundo.config = MemoryConfigStore()
    mundo.medida = mundo.publicar(**valores)
    session = mundo.sesion()
    assert mundo.aplica(session)["revision"] == 2
    _deshace(mundo, session)
    assert mundo.dial(_DIAL) == factory_values()[_DIAL]


def test_solo_se_deshace_una_vez_y_solo_lo_publicado(mundo: Mundo) -> None:
    session = mundo.sesion()
    with pytest.raises(UndoRefused, match="no publicó"):
        _deshace(mundo, session)
    mundo.aplica(session)
    session.applied["undone"] = {"revision": 9, "actor": "ana"}
    with pytest.raises(UndoRefused, match="ya se deshicieron"):
        _deshace(mundo, session)
