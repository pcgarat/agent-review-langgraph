"""`scripts/medir_verify.py` (080 GM17): lo que no llama al modelo."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from agent_review.domain.models import ReviewRequest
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
