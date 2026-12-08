"""Política de claves. No guarda la clave: solo dice si se puede aceptar."""

MINIMO = 12


def clases(clave: str) -> set[str]:
    grupos = set()
    if any(ch.islower() for ch in clave):
        grupos.add("minuscula")
    if any(ch.isupper() for ch in clave):
        grupos.add("mayuscula")
    if any(ch.isdigit() for ch in clave):
        grupos.add("digito")
    return grupos


def repeticion(clave: str) -> bool:
    """True si un mismo carácter se repite cuatro veces seguidas."""
    racha = 1
    for previo, actual in zip(clave, clave[1:]):
        if previo == actual:
            racha += 1
            if racha >= 4:
                return True
        else:
            racha = 1
    return False


def acepta(clave: str) -> bool:
    """Hacen falta longitud, las tres clases y que no haya una racha de cuatro."""
    if len(clave) < MINIMO or repeticion(clave):
        return False
    return clases(clave) == {"minuscula", "mayuscula", "digito"}


def motivo(clave: str) -> str:
    if len(clave) < MINIMO:
        return "corta"
    if acepta(clave):
        return "ok"
    return "clases"
