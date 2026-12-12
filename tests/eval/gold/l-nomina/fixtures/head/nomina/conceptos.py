"""Catálogo de conceptos. El nombre largo no esconde un fallo."""


def numero_de_conceptos_retributivos_del_convenio(codigos: list[str]) -> int:
    vistos: set[str] = set()
    for codigo in codigos:
        if not codigo:
            raise ValueError("codigo")
        vistos.add(codigo)
    return len(vistos)
