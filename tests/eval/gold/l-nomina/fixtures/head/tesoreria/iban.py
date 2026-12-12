"""Identidad de cuentas, después de quitar espacios."""

from tesoreria.mac import mac_coincide


def _compactar(iban: str) -> str:
    return "".join(iban.split()).upper()


def mismo_iban(a: str, b: str) -> bool:
    if not a or not b:
        raise ValueError("iban")
    return _compactar(a) == _compactar(b)


def remesa_integra(cuerpo: bytes, clave: bytes, firma: bytes) -> bool:
    return mac_coincide(cuerpo, clave, firma)
