"""La entrega de Claude no se fía de lo que haya en su carpeta (090)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from agent_review.analyst.layout import DELIVERY_MAX_BYTES, read_delivery
from agent_review.analyst.model import AnalystError


def test_lee_un_fichero_corriente_y_dice_si_falta(tmp_path: Path) -> None:
    (tmp_path / "informe.md").write_text("hola", encoding="utf-8")
    assert read_delivery(tmp_path, "informe.md") == "hola"
    assert read_delivery(tmp_path, "resultado.json") is None
    assert read_delivery(tmp_path / "nada", "informe.md") is None


@pytest.mark.parametrize("clase", ["enlace", "enlace duro", "carpeta", "tubería"])
def test_solo_vale_un_fichero_corriente(tmp_path: Path, clase: str) -> None:
    ajeno = tmp_path / "ajeno"
    ajeno.write_text("secreto", encoding="utf-8")
    entrega = tmp_path / "entrega"
    entrega.mkdir()
    destino = entrega / "informe.md"
    if clase == "enlace":
        destino.symlink_to(ajeno)
    elif clase == "enlace duro":
        os.link(ajeno, destino)
    elif clase == "carpeta":
        destino.mkdir()
    else:
        os.mkfifo(destino)
    with pytest.raises(AnalystError):
        read_delivery(entrega, "informe.md")


def test_la_carpeta_tampoco_puede_ser_un_enlace(tmp_path: Path) -> None:
    real = tmp_path / "real"
    real.mkdir()
    (real / "informe.md").write_text("x", encoding="utf-8")
    (tmp_path / "entrega").symlink_to(real)
    with pytest.raises(AnalystError):
        read_delivery(tmp_path / "entrega", "informe.md")


def test_un_fichero_enorme_se_rechaza(tmp_path: Path) -> None:
    (tmp_path / "informe.md").write_bytes(b"x" * (DELIVERY_MAX_BYTES + 1))
    with pytest.raises(AnalystError):
        read_delivery(tmp_path, "informe.md")
