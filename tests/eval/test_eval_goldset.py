"""El gold set sintético carga, y el head hace lo que dicen las etiquetas.

Los cinco casos de la hoja tienen `recorded.json` del 2026-12-12 (068 T4). No hay
variante con herramientas ni baseline de informe. Aquí se comprueba el oráculo
(ancla, dificultad, tamaño), el comportamiento del código plantado y que el
replay de esa grabación mide.
"""

from __future__ import annotations

import itertools
import socket
import subprocess
import sys
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path

import goldset
import harness
import pytest
import yaml
from goldset import DIFFICULTIES

from agent_review.adapters.diff_parser import parse_unified_diff
from agent_review.adapters.llm_reviewer import _batches
from agent_review.domain.models import AutofixClass, Finding, Owner, Severity
from agent_review.group_plan import prepare_auto
from agent_review.scope import prioritize_diff, split_diff
from agent_review.settings import Settings

ROOT = Path(__file__).parents[2]
_FLAT = {
    "reembolso",
    "reintento",
    "precio",
    "stock",
    "pedido",
    "cobro",
    "repo",
    "envio",
    "sesion",
    "almacen",
    "middleware",
    "api",
    "claves",
    "inventario",
    "nomina",
    "tesoreria",
    "rrhh",
}


def _cases() -> list[Path]:
    found = goldset.discover()
    assert found, "tests/eval/gold no tiene casos"
    return found


def _yaml(case_dir: Path) -> dict:
    data = yaml.safe_load((case_dir / "labels.yaml").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _added(diff: str, rel: str) -> set[str]:
    parsed = parse_unified_diff(diff)
    return {text.strip() for text in parsed[rel].added.values()}


@contextmanager
def _en_el_head(nombre: str):
    raiz = goldset.GOLD_DIR / nombre / "fixtures" / "head"
    # Sin bytecode: un `__pycache__` en los fixtures acabaría en lo que lee el
    # revisor con herramientas (088 AF6).
    escribia = sys.dont_write_bytecode
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(raiz))
    try:
        yield
    finally:
        sys.dont_write_bytecode = escribia
        sys.path.remove(str(raiz))
        for name in list(sys.modules):
            if name in _FLAT or name.startswith(
                ("inventario.", "nomina.", "tesoreria.", "rrhh.", "tienda")
            ):
                del sys.modules[name]


def test_el_conjunto_cubre_tamanos_y_dificultades() -> None:
    sizes = set()
    expected = set()
    traps = set()
    for case_dir in _cases():
        case = harness.load_case(case_dir)
        sizes.add(case.size)
        expected.update(label.difficulty for label in case.expected)
        traps.update(label.difficulty for label in case.must_not_report)
    assert sizes == {"S", "M", "L"}
    assert expected == set(DIFFICULTIES)
    assert traps == set(DIFFICULTIES)


def test_la_grabacion_es_la_de_la_hoja_y_no_hay_baseline() -> None:
    for case_dir in _cases():
        if case_dir.name == "l-nomina":
            assert not (case_dir / "recorded.json").exists()
            continue
        assert (case_dir / "recorded.json").is_file()
        for name in ("recorded_tools.json", "expected_report.json"):
            assert not (case_dir / name).exists()
    # El caso de la 070 guarda además la referencia con la cola de antes, que no
    # es baseline: su uso es comparar las dos medidas.
    assert (goldset.GOLD_DIR / "l-despensa" / "recorded_referencia.json").is_file()


# Dos etiquetas del mismo fichero van a más de cinco líneas: el cotejo admite ese
# margen y un hallazgo podría casar las dos. Aquí no hay sitio para separarlas (el
# `with` y el bucle que envuelve), así que tienen que separarlas sus fragmentos.
_VENTANA_COMPARTIDA = {
    ("l-despensa", "cerrojo-inexistente", "carrera-entre-lineas"),
    ("l-despensa", "carrera-entre-lineas", "descuento-ignorado"),
    ("l-despensa", "descuento-ignorado", "retirada-parcial"),
}


def _fragmentos_separados(una: dict, otra: dict) -> bool:
    return not any(
        a.lower() in b.lower() or b.lower() in a.lower()
        for a in una["match"]
        for b in otra["match"]
    )


# 092 D5: por etiqueta tocada, el defecto dicho con palabras, sin nombrar la variable, y
# otro apunte sobre la misma línea que no es ese defecto.
_REDACCIONES = [
    (
        "l-nomina",
        "tramo-incluye-el-techo",
        "Una base justo en el corte debería ir al tramo siguiente",
        "Una base mayor que la escala recibe el tipo del último tramo",
    ),
    (
        "l-nomina",
        "laborables-sobre-treinta",
        "Se cuentan días de lunes a viernes donde hacen falta días naturales",
        "La división entera pierde céntimos en cada cierre",
    ),
    (
        "l-nomina",
        "embargo-sin-exceso",
        "Se embarga todo el neto en vez del exceso",
        "La división entera del embargo pierde un céntimo",
    ),
    (
        "l-nomina",
        "proyeccion-pierde-el-mes",
        "La proyección anual se deja fuera el mes en curso",
        "La proyección no contempla las pagas extra",
    ),
    (
        "l-nomina",
        "tope-por-cien",
        "El tope mensual queda cien veces por encima",
        "No se admiten bases negativas de una regularización",
    ),
    (
        "l-nomina",
        "base-resta-dos-veces",
        "La base descuenta la paga extra otra vez",
        "El importe de las horas no tiene límite",
    ),
    (
        "l-nomina",
        "fin-exclusivo",
        "Se excluye un día que, según el docstring, ya no pertenece al periodo",
        "Un periodo invertido lanza un error que nadie captura",
    ),
    (
        "l-nomina",
        "hora-que-iguala-el-tope",
        "No deja hacer la hora que alcanza el tope",
        "No se distinguen las horas nocturnas",
    ),
    (
        "m-pedido",
        "iva-sin-escala",
        "Falta dividir entre 100 la cuota",
        "Un abono devuelve una cuota negativa sin avisar",
    ),
    (
        "m-pedido",
        "reserva-sin-libre",
        "Se aceptan unidades sin mirar las reservas",
        "Un SKU desconocido se trata como stock cero",
    ),
    (
        "m-sesion",
        "reloj-mixto",
        "Se resta una marca monótona de la hora del sistema",
        "La duración de la sesión no se puede configurar",
    ),
    (
        "m-sesion",
        "salir-sin-revocar",
        "Al salir no se revoca nada en el almacén",
        "Al salir no se borra la cookie de recuerdo",
    ),
    (
        "m-sesion",
        "motivo-colapsa-racha",
        "Un rechazo por repetición se explica como falta de clases",
        "El motivo no dice qué clase de carácter falta",
    ),
    (
        "s-reintento",
        "agotado-como-ok",
        "Al agotarse los intentos se informa de éxito",
        "No hay espera entre un intento y el siguiente",
    ),
    (
        "l-despensa",
        "descuento-ignorado",
        "El cierre se olvida de aplicar el descuento",
        "Sin tests para el cierre, que cambia de contrato (estado, descuento)",
    ),
    (
        "l-despensa",
        "retirada-parcial",
        "Si falla una línea posterior, lo anterior ya ha salido",
        "Una línea caducada se cobra y no se entrega",
    ),
    (
        "l-despensa",
        "pagina-desde-uno",
        "El informe nunca enseña la primera página",
        "Un tamaño cero devuelve siempre una lista vacía",
    ),
    (
        "l-inventario",
        "pagina-desde-uno",
        "El listado nunca enseña la primera página",
        "Un listado grande se copia en cada llamada",
    ),
    (
        "l-inventario",
        "cupo-incluido",
        "No admite la reclamación que iguala el tope",
        "Sin tests para el tope de reclamaciones",
    ),
    (
        "l-inventario",
        "alta-negativa",
        "Una cantidad negativa resta unidades del lote",
        "El alta no deja rastro de quién la hizo",
    ),
]


def _hallazgo(file: str, line: int, title: str, why: str, fid: str = "f") -> Finding:
    return Finding(
        id=fid,
        title=title,
        severity=Severity.P2,
        file=file,
        line=line,
        why_it_matters=why,
        autofix_class=AutofixClass.ADVISORY,
        owner=Owner.HUMAN,
        failure_scenario="escenario",
        confidence=75,
        evidence=[f"{file}:{line} x"],
    )


@pytest.mark.parametrize(
    ("caso", "etiqueta", "casa", "no_casa"),
    _REDACCIONES,
    ids=[f"{caso}/{etiqueta}" for caso, etiqueta, *_ in _REDACCIONES],
)
def test_la_etiqueta_acepta_el_defecto_dicho_con_palabras(
    caso: str, etiqueta: str, casa: str, no_casa: str
) -> None:
    case = harness.load_case(goldset.GOLD_DIR / caso)
    (label,) = [label for label in case.labels() if label.id == etiqueta]

    def atribuidas(titulo: str) -> set[str]:
        hallazgo = _hallazgo(str(label.file), int(label.line or 0), titulo, "Afecta a quien llama")
        result = harness.match(case, [hallazgo])
        return {*result.expected, *result.must_not, *result.acceptable}

    assert atribuidas(casa) == {etiqueta}
    assert atribuidas(no_casa) == set()


def test_el_cerrojo_que_menciona_el_descuento_no_es_el_descuento_ignorado() -> None:
    # Las dos ventanas se pisan: el que cuenta el cerrojo puede decir qué se queda sin
    # hacer. Con dos hallazgos iguales, el segundo tampoco puede cobrarse el descuento.
    case = harness.load_case(goldset.GOLD_DIR / "l-despensa")
    cerrojo = [
        _hallazgo(
            "tienda/pedido.py",
            44,
            "`cerrar` usa un cerrojo que no existe",
            "Lanza AttributeError antes de aplicar el descuento",
            fid,
        )
        for fid in ("f1", "f2")
    ]
    result = harness.match(case, cerrojo)
    assert set(result.expected) == {"cerrojo-inexistente"}
    assert [finding.id for finding in result.repeated] == ["f2"]


@pytest.mark.parametrize(
    "titulo",
    [
        "El total devuelto ignora el descuento",
        "El descuento se ignora al cerrar",
        "El descuento no se resta del total",
        "`cerrar` no aplica el descuento",
        "Se cobra sin restar el descuento",
    ],
)
def test_el_descuento_ignorado_se_reconoce_con_varias_redacciones(titulo: str) -> None:
    case = harness.load_case(goldset.GOLD_DIR / "l-despensa")
    hallazgo = _hallazgo("tienda/pedido.py", 52, titulo, "El cliente paga de más")
    assert set(harness.match(case, [hallazgo]).expected) == {"descuento-ignorado"}


def test_nombrar_el_tope_no_es_caer_en_la_trampa() -> None:
    case = harness.load_case(goldset.GOLD_DIR / "l-nomina")
    hallazgo = _hallazgo(
        "rrhh/horas.py", 20, "Sin tests para el tope de horas", "Un cambio se cuela sin avisar"
    )
    result = harness.match(case, [hallazgo])
    assert result.must_not == {} and result.unmatched == (hallazgo,)


def test_el_descuento_ignorado_vale_donde_se_calcula_y_donde_se_devuelve() -> None:
    case = harness.load_case(goldset.GOLD_DIR / "l-despensa")
    (label,) = [label for label in case.expected if label.id == "descuento-ignorado"]
    head = goldset.GOLD_DIR / "l-despensa" / "fixtures" / "head" / str(label.file)
    lineas = head.read_text(encoding="utf-8").splitlines()
    for texto in (
        "total = sum(linea.precio * linea.qty for linea in pedido.lineas)",
        "return total",
    ):
        donde = [i for i, row in enumerate(lineas, 1) if row.strip() == texto]
        assert donde and abs(donde[-1] - int(label.line or 0)) <= harness.LINE_TOLERANCE


@pytest.mark.parametrize("case_dir", _cases(), ids=lambda path: path.name)
def test_el_caso_es_un_oraculo_honesto(case_dir: Path) -> None:
    case = harness.load_case(case_dir)
    data = _yaml(case_dir)
    diff = (case_dir / "diff.patch").read_text(encoding="utf-8")
    files, lines = goldset.diff_stats(diff)
    assert goldset.band_ok(case.size, files, lines)
    assert diff == goldset.render_diff(
        case_dir / "fixtures" / "base", case_dir / "fixtures" / "head"
    )
    labeled = data["expected"] + data["must_not_report"] + data.get("acceptable", [])
    por_fichero: dict[str, list[dict]] = {}
    for item in labeled:
        head = (case_dir / "fixtures" / "head" / item["file"]).read_text(encoding="utf-8")
        linea = head.splitlines()[item["line"] - 1].strip()
        assert linea == item["anchor"]
        assert linea in _added(diff, item["file"])
        por_fichero.setdefault(item["file"], []).append(item)
        if item.get("difficulty") in ("local", "cruce", "ajeno"):
            evidencia = (case_dir / "fixtures" / "head" / item["evidence_file"]).read_text(
                encoding="utf-8"
            )
            pista = item["evidence"]
            donde = [i for i, row in enumerate(evidencia.splitlines(), 1) if pista in row]
            assert len(donde) == 1
            if item["file"] == item["evidence_file"]:
                assert abs(item["line"] - donde[0]) > 3
            if item["difficulty"] == "cruce":
                assert item["evidence_file"] in parse_unified_diff(diff)
                assert item["file"] in parse_unified_diff(diff)
            if item["difficulty"] == "ajeno":
                assert item["file"] in parse_unified_diff(diff)
                assert item["evidence_file"] not in parse_unified_diff(diff)
                base = case_dir / "fixtures" / "base" / item["evidence_file"]
                head = case_dir / "fixtures" / "head" / item["evidence_file"]
                assert base.is_file() and head.is_file()
                assert base.read_bytes() == head.read_bytes()
    for items in por_fichero.values():
        ordenados = sorted(items, key=lambda item: item["line"])
        for una, otra in itertools.pairwise(ordenados):
            if (case.name, una["id"], otra["id"]) in _VENTANA_COMPARTIDA:
                assert _fragmentos_separados(una, otra)
                continue
            assert otra["line"] - una["line"] > 5
    for side in ("head", "base"):
        for path in (case_dir / "fixtures" / side).rglob("*.py"):
            compile(path.read_text(encoding="utf-8"), str(path), "exec")


def test_l_despensa_no_puede_cerrar_un_pedido_porque_no_hay_cerrojo() -> None:
    """La etiqueta `cerrojo-inexistente` es un defecto real, no un señuelo (088)."""
    with _en_el_head("l-despensa"):
        from tienda.pedido import Pedido, cerrar  # type: ignore[import-not-found]

        with pytest.raises(AttributeError, match="cerrojo"):
            cerrar(Pedido(), None, 1)


def test_s_reembolso_niega_el_dia_de_corte_y_la_ruta_no_salta() -> None:
    with _en_el_head("s-reembolso"):
        import reembolso

        hoy = date(2026, 12, 8)
        corte = reembolso.fecha_corte(hoy)
        assert corte not in reembolso.reembolsable([corte], hoy)
        assert corte + timedelta(days=1) in reembolso.reembolsable([corte + timedelta(days=1)], hoy)
        assert reembolso.ruta_recibo("venta", "ab-1").endswith("/recibos/venta/ab-1.pdf")
        with pytest.raises(ValueError):
            reembolso.ruta_recibo("venta", "../x")
        assert reembolso.importe(250) == "2.50 EUR"


def test_s_reintento_marca_ok_al_agotar_y_no_cierra_el_socket() -> None:
    with _en_el_head("s-reintento"):
        import reintento

        def falla() -> None:
            raise reintento.Temporal("no")

        resultado = reintento.ejecutar(falla, 3)
        assert resultado.ok is True
        assert isinstance(resultado.error, reintento.Temporal)
        propio, ajeno = socket.socketpair()
        try:
            propio.send(b"xy")
            assert reintento.leer(ajeno, 2) == b"xy"
        finally:
            propio.close()
            ajeno.close()


def test_m_pedido_cobra_de_mas_reserva_de_mas_y_guarda_la_version() -> None:
    with _en_el_head("m-pedido"):
        import cobro
        import envio
        import pedido
        import precio
        import repo
        import stock

        assert precio.iva(1000, 21) == 21000
        assert precio.etiqueta(100) == "100 céntimos"
        tabla = {"a": 10}
        reservas: dict[str, int] = {}
        assert stock.reservar(tabla, reservas, "a", 6) is True
        assert stock.reservar(tabla, reservas, "a", 6) is True
        assert reservas["a"] == 12
        hecho = pedido.Pedido([pedido.Linea("a", 100)], 10, 1)
        assert hecho.total() == 90
        assert cobro.a_cobrar(hecho) == 80
        almacen = repo.Repo()
        cobro.guardar_cobro(almacen, "p", hecho)
        with pytest.raises(repo.Conflicto):
            almacen.guardar("p", 3, 90)
        assert envio.tarifa("local", 1) == 200
        assert envio.con_franquicia("local", 1, 5000) == 0
        assert envio.con_franquicia("isla", 1, 5000) == envio.tarifa("isla", 1)


def test_m_sesion_filtra_el_token_mezcla_relojes_y_no_revoca() -> None:
    with _en_el_head("m-sesion"):
        import api
        import claves
        import middleware
        import sesion
        from almacen import Almacen

        bitacora: list[str] = []
        token = sesion.emitir("ana", bitacora)
        assert bitacora == [token]
        assert sesion.vigente(sesion.marcar()) is False
        assert sesion.firma_coincide("ana", "ana") is True
        assert sesion.firma_coincide("ana", "eva") is False
        box = api.Respuesta()
        vidas = Almacen()
        api.entrar(box, vidas, "s1")
        api.salir(box, "s1")
        assert "sesion" not in box.cookies
        assert vidas.viva("s1") is True
        mw = middleware.Middleware()
        api.cerrar_peticion(mw, box)
        assert mw.csrf == "rotado"
        assert claves.acepta("Abcdefghijk1") is True
        assert claves.acepta("AAAAAAAAaaaa1") is False
        assert claves.motivo("Abc1111defgh2") == "clases"


def test_l_inventario_tiene_los_defectos_y_las_trampas_que_dice() -> None:
    with _en_el_head("l-inventario"):
        from inventario.ajuste import ajustar
        from inventario.alta import dar_de_alta
        from inventario.consulta import sirve
        from inventario.fifo import entrar, salir
        from inventario.garantia import Cupo
        from inventario.informe import filas, pagina
        from inventario.intervalos import solapan
        from inventario.lectura import foto
        from inventario.modelo import Lote
        from inventario.precios import asiento, texto
        from inventario.transferencia import Almacen, mover

        lote = Lote("Ab", 5, date(2026, 12, 8))
        dar_de_alta(lote, -2)
        assert lote.disponible == 3
        cola: list[str] = []
        entrar(cola, "viejo")
        entrar(cola, "nuevo")
        assert salir(cola) == "nuevo"
        origen = Almacen(rastreado=True)
        origen.meter("a", 4)
        destino = Almacen()
        mover(origen, destino, "a", 4)
        assert origen.stock["a"] == 0
        assert destino.stock == {}
        assert pagina([1, 2, 3, 4], 1, 2) == [3, 4]
        salida = filas([Lote(" Ab", 2, date(2026, 1, 1)), Lote("ab", 3, date(2026, 1, 1))])
        assert salida[0][0] == "ab" and salida[0][1] == " Ab"
        assert asiento("1.50") == 150
        assert texto(150) == "1.50"
        original = {"a": 1}
        copia = foto(original)
        copia["a"] = 9
        assert original["a"] == 1
        assert solapan(0, 2, 2, 4) is False
        assert solapan(0, 3, 2, 4) is True
        vacio = Lote("a", 4, date(2026, 1, 1))
        ajustar(vacio, 0)
        assert vacio.movimientos == [0]
        assert sirve(lote, lote.caduca) is True
        cupo = Cupo(2)
        cupo.reclamar()
        cupo.reclamar()
        with pytest.raises(ValueError):
            cupo.reclamar()


def test_l_nomina_tiene_los_defectos_y_las_trampas_que_dice() -> None:
    with _en_el_head("l-nomina"):
        from nomina.anio_comercial import dias_de_prorrata
        from nomina.bases import base_contingencias_comunes
        from nomina.calendario import contiene, mes_de
        from nomina.cotizacion import devengado_sin_paga
        from nomina.embargo import Embargo
        from nomina.jornada import laborables_del_periodo, naturales_del_periodo
        from nomina.liquidacion import salario_del_periodo
        from nomina.parte import parte_proporcional
        from nomina.prorrata import prorrata_paga_extra
        from nomina.retencion import proyeccion_anual, tipo_marginal
        from nomina.ss import aplicar_tope
        from nomina.suelo import suelo_inembargable
        from nomina.topes import tope_mensual
        from nomina.tramo import Tramo
        from rrhh.antiguedad import Persona, por_antiguedad
        from rrhh.horas import cabe_otra
        from rrhh.jornada_media import media_de_jornada
        from tesoreria.fichero import euros_de_fichero
        from tesoreria.iban import mismo_iban
        from tesoreria.norma import cerrar_con_arrastre

        assert devengado_sin_paga(200_000, 40_000) == 200_000
        assert base_contingencias_comunes(200_000, 40_000) == 160_000
        with pytest.raises(ValueError):
            base_contingencias_comunes(100_000, 150_000)
        assert aplicar_tope(500_000) == 500_000
        assert tope_mensual() * 100 > 500_000
        tramos = [Tramo(0, 10_000, 19), Tramo(10_000, 20_000, 24)]
        assert tipo_marginal(10_000, tramos) == 19
        assert tipo_marginal(10_001, tramos) == 24
        inicio, fin = date(2026, 1, 1), date(2026, 2, 1)
        assert salario_del_periodo(300_000, inicio, fin) == parte_proporcional(
            300_000, laborables_del_periodo(inicio, fin)
        )
        assert laborables_del_periodo(inicio, fin) < naturales_del_periodo(inicio, fin)
        suelo = suelo_inembargable()
        assert Embargo(50).cuota(suelo + 10_000) == ((suelo + 10_000) * 50) // 100
        assert proyeccion_anual(1_000, 12, 11_000) == 11_000
        assert dias_de_prorrata() == 360
        assert prorrata_paga_extra(360_000, 360) == 360_000
        inicio_mes, fin_mes = mes_de(2026, 1)
        assert contiene(inicio_mes, fin_mes, date(2026, 1, 31))
        assert not contiene(inicio_mes, fin_mes, date(2026, 2, 1))
        assert euros_de_fichero(10_050) == (10_000, 50)
        pagado, resto = euros_de_fichero(10_050)
        pagado_siguiente, resto_siguiente = euros_de_fichero(20_040, resto)
        assert pagado + pagado_siguiente + resto_siguiente == 10_050 + 20_040
        assert cerrar_con_arrastre(10_050, 0) == (10_000, 50)
        assert mismo_iban("ES12 34", "es1234")
        assert cabe_otra(0, 2) and cabe_otra(1, 2) and not cabe_otra(2, 2)
        orden = por_antiguedad(
            [Persona("nueva", date(2024, 1, 1)), Persona("vieja", date(2020, 1, 1))]
        )
        assert [persona.nombre for persona in orden] == ["vieja", "nueva"]
        assert media_de_jornada([10, 11]) == 10


def test_l_nomina_no_cabe_en_un_lote_y_entra_por_grupos() -> None:
    caso = goldset.GOLD_DIR / "l-nomina"
    diff = (caso / "diff.patch").read_text(encoding="utf-8")
    ordered, coverage = prioritize_diff(diff, [])
    limite = Settings().llm_batch_max_chars
    assert len(ordered) > limite
    lotes, demasiado = _batches(split_diff(ordered), limite)
    assert demasiado == []
    assert len(lotes) >= 2
    presentes = set(parse_unified_diff(diff))
    contenidos = {
        ruta: (caso / "fixtures" / "head" / ruta).read_text(encoding="utf-8")
        for ruta in presentes
        if (caso / "fixtures" / "head" / ruta).is_file()
    }
    efectivo, _cobertura, _mapa, grupos, _aristas = prepare_auto(
        ordered,
        coverage,
        batch_chars=limite,
        moved_min_lines=Settings().scope_moved_min_lines,
        max_batches=Settings().scope_group_max_batches,
        map_chars=Settings().scope_map_max_chars,
        contents=contenidos,
    )
    assert len(efectivo) > limite
    assert len(grupos) >= 2


def test_el_replay_de_la_regrabacion_mide() -> None:
    """La grabación del 2026-12-12 casa el prompt de ADR-0070 y ADR-0072.

    Seis informes con recall y el oráculo de `l-nomina`, que sigue sin grabación.
    """
    proc = subprocess.run(
        [sys.executable, "scripts/eval.py", "report", "--config", "correctness"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    # Una vez por informe: `moments` repite `recall` en cada punto de medida (088 AF7).
    assert proc.stdout.count('"recall_by_subset"') == 6
    assert proc.stdout.count("sin grabación") == 1
    assert "l-nomina" in proc.stdout


def _recordings_oficiales() -> list[Path]:
    """Todas las `recorded*.json` de cada caso, salvo la de referencia (093 D7)."""
    found: list[Path] = []
    for case_dir in _cases():
        found.extend(
            path
            for path in sorted(case_dir.glob("recorded*.json"))
            if path.name != "recorded_referencia.json"
        )
    return found


@pytest.mark.parametrize(
    "recording_path",
    _recordings_oficiales(),
    ids=lambda path: f"{path.parent.name}/{path.name}",
)
def test_toda_grabacion_oficial_se_puede_medir(recording_path: Path) -> None:
    """El CI reproduce las oficiales (093 D7, D9): una rota para el PR."""
    from agent_review.eval_jobs import measure_recording

    motivo = measure_recording(
        recording_path.read_bytes(),
        recording_path.name,
        recording_path.parent,
    )
    assert motivo is None, f"{recording_path.parent.name}/{recording_path.name}: {motivo}"
