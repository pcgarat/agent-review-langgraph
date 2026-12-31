from __future__ import annotations

import re
from collections.abc import Sequence

from agent_review.domain.models import ProtectedSubject

# Pistas que marcan temas sensibles: nunca se arreglan solos.
# Compartido por las personas (estatica y LLM) para que la clasificacion de
# subject sea una sola fuente de verdad.
# Casan desde el principio de una palabra, y con `@` la palabra entera: buscadas como
# trozo, `eval` estaba en «revalida» y `auth` en «author». Un tema protegido se publica
# aunque el verificador no lo confirme (097 D4), asi que marcar de mas tiene precio (099).
# Un `_`, un guion o una mayuscula intermedia separan palabras: `access_token`.
_PROTECTED_HINTS: tuple[tuple[str, ProtectedSubject], ...] = (
    (
        r"(?:un|re)?auth[nz]?@|autentic|(?:un)?authori[sz]|(?:un|re)?authenticat"
        r"|permission|permiso|privileg|access control|jwts?@|oauth",
        ProtectedSubject.AUTHORIZATION_AUTHENTICATION,
    ),
    (
        r"passwords?@|passwd@|secrets?@|tokens?@|api[ _-]?keys?@"
        r"|private[ _-]key|credential",
        ProtectedSubject.SECRETS_EXPOSURE,
    ),
    (
        r"sql@|sqli@|injection|(?<![_-])eval(?![\w-])|exec\(|shell@|deserial|unserialize"
        r"|xss@|(?:un)?sanitiz",
        ProtectedSubject.INJECTION,
    ),
    (
        r"memory@|buffer|overflow|use-after-free|null pointer|segfault",
        ProtectedSubject.MEMORY_SAFETY,
    ),
    (
        r"concurren|race conditions?@|deadlock"
        r"|(?:multi)?thread(?:s|ed|ing)?@|mutex|lock(?:s|ed|ing)?@|atomic",
        ProtectedSubject.CONCURRENCY,
    ),
    (
        r"data[ -]loss|delete[sd]?@|drop table|migration|overwrit",
        ProtectedSubject.DATA_LOSS,
    ),
    (
        r"[bs]?crypt|encrypt|decrypt|hash|cipher|md5@|sha1@",
        ProtectedSubject.CRYPTOGRAPHY,
    ),
    (
        r"public[ -]api|breaking change|backwards?@|interface change|deprecat",
        ProtectedSubject.PUBLIC_CONTRACT,
    ),
)
_WORD_END = r"(?![^\W_])"
_HINT_PATTERNS = tuple(
    (re.compile(rf"(?<![^\W_])(?:{hint.replace('@', _WORD_END)})"), subject)
    for hint, subject in _PROTECTED_HINTS
)
# Una ruta o un nombre de fichero dice donde esta el codigo, no de que trata. No lo son
# `SQL/shell`, `password/secret/token` ni `request.auth`: hace falta una barra delante, una
# raiz conocida o una extension de fichero.
_PATHS = re.compile(
    r"(?<!\w)/[\w.-]+(?:/[\w.<>*{}-]*)*"  # /api/eval/push
    r"|(?<!\w)(?:src|tests?|docs|app|lib|scripts|\.git|\.github)/[\w./<>*{}-]*"  # tests/eval/gold
    r"|(?:[\w.-]+/)*[\w-]+\.(?:py|js|jsx|ts|tsx|php|go|rs|java|kt|rb|cs|c|h|cpp|sh|sql|md|txt"
    r"|ya?ml|json|toml|ini|cfg|xml|html|vue|s?css|twig|tf|lock)\b(?!\()"  # auth.md
)
_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def slug(value: str) -> str:
    """Identificador corto y estable a partir de texto libre."""
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:40]


def shorten_title(text: str, limit: int = 100) -> str:
    """Recorta a `limit` sin partir una palabra y sin puntos suspensivos.

    El contrato fija `title` a 100 caracteres; un corte duro dejaba cabos a media
    palabra ("...on every se"), que se leen como un error. Se normaliza el espaciado
    y se corta en la ultima frontera de palabra que quepa.
    """
    clean = " ".join(text.split())
    if len(clean) <= limit:
        return clean
    cut = clean[:limit].rsplit(" ", 1)[0].rstrip(" ,;:.…-")
    return cut or clean[:limit].rstrip()


def guess_protected_subject(text: str) -> ProtectedSubject | None:
    """Infere un tema protegido a partir de las pistas del texto.

    Es un ultimo recurso: la persona puede declarar el subject explicitamente y
    entonces no se infiere. Mejor pecar de conservador (marcar) que dejar pasar.
    """
    words = _CAMEL.sub(" ", _PATHS.sub(" ", text)).lower()
    for pattern, subject in _HINT_PATTERNS:
        if pattern.search(words):
            return subject
    return None


def redact_text(text: str, secrets: Sequence[str]) -> str:
    """Sustituye secretos en texto que puede salir del proceso o del checkout.

    Vive aquí y no en el adaptador del CLI porque también la usa la traza (079): un
    secreto de menos de 8 caracteres no se tapa, para no destrozar el texto.
    """
    cleaned = text
    for secret in secrets:
        token = secret.strip()
        if len(token) < 8:
            continue
        cleaned = cleaned.replace(token, "***")
    return cleaned
