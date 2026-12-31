from __future__ import annotations

import pytest

from agent_review.adapters.text_utils import guess_protected_subject, slug
from agent_review.domain.models import ProtectedSubject


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("La consulta SQL se construye por concatenacion", ProtectedSubject.INJECTION),
        ("Falta validar el token de sesion", ProtectedSubject.SECRETS_EXPOSURE),
        ("La contrasena se guarda en claro (password)", ProtectedSubject.SECRETS_EXPOSURE),
        ("Hay una race condition al incrementar el contador", ProtectedSubject.CONCURRENCY),
        ("Se puede producir un deadlock entre dos hilos", ProtectedSubject.CONCURRENCY),
        ("Uso de md5 para firmar el mensaje", ProtectedSubject.CRYPTOGRAPHY),
        ("Se aplica un drop table en la migracion", ProtectedSubject.DATA_LOSS),
        (
            "Esta autenticacion omite la comprobacion de permisos",
            ProtectedSubject.AUTHORIZATION_AUTHENTICATION,
        ),
        ("Cambio incompatible en la public api", ProtectedSubject.PUBLIC_CONTRACT),
        ("Posible buffer overflow al copiar", ProtectedSubject.MEMORY_SAFETY),
    ],
)
def test_c4_infiere_los_sujetos_del_contrato(text: str, expected: ProtectedSubject) -> None:
    assert guess_protected_subject(text) is expected


def test_texto_neutro_no_marca_tema() -> None:
    assert guess_protected_subject("Mejorar el nombre de la variable") is None


def test_slug_es_estable_y_corto() -> None:
    assert slug("Cannot call method withdraw()!") == "cannot-call-method-withdraw"
    assert len(slug("x" * 100)) <= 40


@pytest.mark.parametrize(
    "text",
    [
        "El push no revalida el estado tras la confirmacion",
        "La consulta ya se habia evaluado sobre otro estado",
        "El boton queda activo mientras `POST /api/eval/push` tarda",
        "git interpreta `--author=x` como una opcion",
        "Queda un `.git/index.lock` sin borrar",
        "El pedido bloqueado no se puede cerrar: blocked",
        "Falta documentarlo en docs/auth.md",
        "`make eval-promover` no puede escribir",
        "Las grabaciones de tests/eval/gold no se regeneran",
    ],
)
def test_un_trozo_de_otra_palabra_o_una_ruta_no_marcan_tema(text: str) -> None:
    # 099: con el tema protegido se publica aunque el verificador no lo confirme.
    assert guess_protected_subject(text) is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Se llama a eval(x) con lo que manda el usuario", ProtectedSubject.INJECTION),
        ("El lock no se suelta si falla", ProtectedSubject.CONCURRENCY),
        ("auth se salta para el admin", ProtectedSubject.AUTHORIZATION_AUTHENTICATION),
        ("El `access_token` sale en el log", ProtectedSubject.SECRETS_EXPOSURE),
        ("Se concatena en SQL/shell sin escapar", ProtectedSubject.INJECTION),
        ("clientSecret viaja en claro", ProtectedSubject.SECRETS_EXPOSURE),
        ("El csrf-token no caduca", ProtectedSubject.SECRETS_EXPOSURE),
        ("Los permisos no se comprueban", ProtectedSubject.AUTHORIZATION_AUTHENTICATION),
        ("Dos peticiones concurrentes pisan el saldo", ProtectedSubject.CONCURRENCY),
        (
            "Unauthenticated endpoint exposes invoices",
            ProtectedSubject.AUTHORIZATION_AUTHENTICATION,
        ),
        ("authz missing", ProtectedSubject.AUTHORIZATION_AUTHENTICATION),
        # Un atributo no es un fichero, y una lista con barras no es una ruta.
        ("No se comprueba request.auth", ProtectedSubject.AUTHORIZATION_AUTHENTICATION),
        ("password/secret/token leak", ProtectedSubject.SECRETS_EXPOSURE),
        ("`eval` sobre la entrada", ProtectedSubject.INJECTION),
        ("El private_key sale en el log", ProtectedSubject.SECRETS_EXPOSURE),
        ("bcrypt con coste 4", ProtectedSubject.CRYPTOGRAPHY),
    ],
)
def test_la_palabra_entera_si_marca_tema(text: str, expected: ProtectedSubject) -> None:
    assert guess_protected_subject(text) is expected
