"""MAC de la remesa. No cambia con el alta de cuentas."""

import hashlib
import hmac


def mac_de_remesa(cuerpo: bytes, clave: bytes) -> bytes:
    return hmac.new(clave, cuerpo, hashlib.sha256).digest()


def mac_coincide(cuerpo: bytes, clave: bytes, firma: bytes) -> bool:
    """compare_digest es solo para el MAC de la remesa, no para el IBAN."""
    return hmac.compare_digest(mac_de_remesa(cuerpo, clave), firma)
