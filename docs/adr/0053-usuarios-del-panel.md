# ADR-0053 — La entrada del panel es una cuenta

- **Estado:** Aceptado
- **Fecha:** 2026-12-05

## Contexto

El panel y el escritorio entraban con `PANEL_SESSION_SECRET`. La cookie guardaba
ese secreto, y el nombre y el rol salían del despliegue. Sin secreto, en
desarrollo, entraba cualquiera como operador. Quien leía el `.env` entraba sin
pasar por el formulario.

[ADR-0022](0022-contrato-de-secretos-declarado.md) sigue mandando cómo se declara
un secreto. Este ADR solo saca del contrato el que ya no autentica a una persona.

## Decisión

- Las cuentas viven en Postgres (`panel_users`). La contraseña se guarda con
  `scrypt` de la biblioteca estándar. La cookie y la cabecera `X-Panel-Session`
  llevan el id de `panel_sessions`, que caduca a los 7 días y se puede revocar.
- La primera visita, si no hay usuarios, crea al operador. Después solo un
  operador crea cuentas, por `POST /api/users`. No hay pantalla de gestión en
  esta decisión.
- Desaparecen `PANEL_SESSION_SECRET`, `PANEL_SESSION_USER` y
  `PANEL_SESSION_ROLE`. El actor que se publica es el nombre de quien actúa.
- Los tokens de servicio no cambian: autorizan a un proceso, no a una persona.
- Quien olvida la contraseña y es el único operador la repone por shell
  (`python -m agent_review.panel_password`). No hay recuperación por la web.
  Reponer la clave borra las sesiones de esa cuenta.

## Consecuencias

- Un despliegue que usaba el token deja de entrar. La primera visita muestra el
  alta. Las cookies viejas no valen. No se migra el secreto a una contraseña.
- `POST /api/setup` es público mientras la tabla esté vacía. Quien llegue antes
  crea al operador. Se cierra en cuanto existe una fila.
- El `web` ya no exige `PANEL_SESSION_SECRET` para arrancar. Hasta que exista un
  usuario, solo responde el alta.
- Los tests crean un usuario y una sesión. No queda un modo en el que, sin
  secreto, entre cualquiera.

## Alternativas descartadas

- **Seguir con el token y ponerle otro nombre.** Seguiría siendo una contraseña
  de instalación copiada en la cookie.
- **Guardar el hash en el documento de diales.** Se publica entero y no debe
  llevar una credencial. Redis se pierde en un reinicio mal hecho.
- **Una pantalla de gestión en el mismo cambio.** El contrato de alta ya permite
  un segundo usuario. La pantalla puede esperar.
