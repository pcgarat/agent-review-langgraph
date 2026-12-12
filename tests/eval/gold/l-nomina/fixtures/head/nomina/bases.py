"""Base de cotización por contingencias comunes."""

from nomina.cotizacion import devengado_sin_paga


def base_contingencias_comunes(salario: int, paga_extra_cobrada: int) -> int:
    devengado = devengado_sin_paga(salario, paga_extra_cobrada)
    if devengado < 0 or paga_extra_cobrada < 0 or paga_extra_cobrada > devengado:
        raise ValueError("importe")
    return devengado - paga_extra_cobrada


def base_horas_extra(importe: int) -> int:
    if importe < 0:
        raise ValueError("importe")
    return importe
