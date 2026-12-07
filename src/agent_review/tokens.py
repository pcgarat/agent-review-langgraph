CHARS_PER_TOKEN = 4


def estimate_tokens(*parts: str) -> int:
    """Caracteres de cada cadena, partidos por CHARS_PER_TOKEN. No acepta el tope de salida."""
    return sum(len(part) // CHARS_PER_TOKEN for part in parts)
