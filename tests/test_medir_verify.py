"""`scripts/medir_verify.py` (080 GM17): lo que no llama al modelo."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest
from test_policy import make_finding

from agent_review.domain.models import (
    Decision,
    FindingAction,
    Impact,
    PublicationMode,
    ReviewRequest,
    Trigger,
)
from agent_review.ports.verifier import Verdict, VerificationResult

_PATH = Path(__file__).resolve().parents[1] / "scripts" / "medir_verify.py"
_SPEC = importlib.util.spec_from_file_location("medir_verify", _PATH)
assert _SPEC is not None and _SPEC.loader is not None
medir = importlib.util.module_from_spec(_SPEC)
sys.modules["medir_verify"] = medir
_SPEC.loader.exec_module(medir)


def test_los_anchos_son_enteros_positivos() -> None:
    assert medir._anchos("1,3") == [1, 3]
    assert medir._anchos(" 2 ") == [2]
    for malo in ("", "0", "1,-2"):
        with pytest.raises(SystemExit):
            medir._anchos(malo)


def test_la_medida_no_reutiliza_veredictos_ni_el_saldo_de_la_review() -> None:
    request = ReviewRequest(repo="acme/api", pr_id=107, head_sha="abc")
    estado = {"request": request, "verifications": {"f1": "viejo"}, "merged": []}
    copia = medir._con_clave_propia(estado, 3)
    assert copia["verifications"] == {}
    nueva = ReviewRequest.model_validate(copia["request"])
    assert nueva.pipeline_id.startswith("medida-3-")
    assert nueva.review_key != request.review_key
    assert estado["verifications"] == {"f1": "viejo"}
    assert estado["request"] is request


def test_el_veredicto_sale_como_texto() -> None:
    resultado = VerificationResult(finding_id="f", verdict=Verdict.UNPROVEN, reason="x")
    assert medir._veredicto(resultado) == "unproven"
    assert medir._veredicto({"verdict": "refuted"}) == "refuted"


def test_cada_hallazgo_sale_con_su_veredicto_y_lo_que_hizo_la_politica() -> None:
    # 099 D6: sin el motivo y las citas no se sabe por qué se cayó un defecto.
    vistos = VerificationResult(
        finding_id="f-1",
        verdict=Verdict.CONFIRMED,
        impact=Impact.FAILURE,
        trigger=Trigger.CODE,
        reason="leído",
        evidence=["src/foo.py:10 x"],
        files_read=["src/foo.py"],
    )
    juzgado, sin_juzgar = make_finding(id="f-1"), make_finding(id="f-2")
    filas = medir.veredictos(
        {
            "merged": [juzgado, sin_juzgar],
            "verifications": {"f-1": vistos},
            "decisions": [
                Decision(
                    finding_id="f-1",
                    action=FindingAction.REPORT,
                    reason="",
                    policy_version="1",
                    matched_rule="gate:hold",
                    publication=PublicationMode.DROP,
                )
            ],
        }
    )
    assert filas[0]["verdict"] == "confirmed"
    assert (filas[0]["impact"], filas[0]["trigger"]) == ("failure", "code")
    assert filas[0]["evidence"] == ["src/foo.py:10 x"]
    assert (filas[0]["publicado"], filas[0]["regla"]) == (False, "gate:hold")
    assert "files_read" not in filas[0]
    assert "verdict" not in filas[1] and "publicado" not in filas[1]
