from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Protocol, runtime_checkable

from agent_review.domain.models import Finding, FindingReadings, Verdict, VerificationResult

# Reexportados: el contrato del puerto y el tipo de estado/outcome son el mismo
# objeto de dominio (009 VF1/VF10). Los consumidores pueden importar de aqui o
# de `domain.models`.
__all__ = ["SiteVerifierPort", "Verdict", "VerificationResult", "VerifierPort"]


@runtime_checkable
class VerifierPort(Protocol):
    """Segundo juicio independiente sobre una hipótesis del revisor (009 V1).

    Recibe **un** hallazgo y devuelve **un** veredicto. El nodo `verify` lo inyecta;
    sin puerto el nodo es un paso directo (todo `unverified`). Si el puerto cumple
    además `SiteVerifierPort`, el nodo usa ese método.

    `readings` (048 D6): lo que el revisor leyó y lo que citó sin leer. El nodo
    solo lo pasa cuando lo tiene.
    """

    name: str

    def verify(
        self,
        finding: Finding,
        *,
        repo: str,
        head_sha: str,
        base_sha: str = "",
        diff: str = "",
        review_key: str = "",
        readings: FindingReadings | None = None,
    ) -> VerificationResult: ...


@runtime_checkable
class SiteVerifierPort(VerifierPort, Protocol):
    """Verificador que juzga de una vez los hallazgos de un sitio del código (096 D3)."""

    def verify_site(
        self,
        findings: Sequence[Finding],
        *,
        repo: str,
        head_sha: str,
        base_sha: str = "",
        diff: str = "",
        review_key: str = "",
        readings: Mapping[str, FindingReadings] | None = None,
    ) -> list[VerificationResult]:
        """Un resultado por hallazgo, en su orden.

        Los que describen el mismo defecto llevan el mismo veredicto y los mismos
        `defect_ids`. `readings` va por id de hallazgo.
        """
        ...
