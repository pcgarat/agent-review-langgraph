Última modificación: 2026-12-06 | Creado: 2026-12-05

# Usuarios del panel

> **Estado:** implementada
>
> **Implementada:** 2026-12-06. Vive en `accounts.py`, la migración `0014`
> (`panel_users`, `panel_sessions`) y las rutas `/api/setup`, `/api/session` y
> `/api/users`.

Hoy el panel y el escritorio entran con un secreto compartido,
`PANEL_SESSION_SECRET`. Quien lo pega recibe una cookie cuyo valor **es** ese
secreto, y el nombre y el rol no son de una persona: salen de
`PANEL_SESSION_USER` y `PANEL_SESSION_ROLE`. Sin secreto, en desarrollo, entra
cualquiera como operador. Eso no es una sesión: es una contraseña de instalación
copiada en la cookie.

## Objetivo

Quien abre el panel o el escritorio entra con nombre de usuario y contraseña.
La cookie guarda un identificador de sesión opaco, no la contraseña ni un
secreto del `.env`. La primera vez, si no hay ningún usuario, la misma pantalla
pide crear esa cuenta. Ese primer usuario es operador: si no, nadie podría
publicar ni ejecutar comandos.

El actor que se publica en un pull request pasa a ser el nombre de usuario de
quien actúa, no un nombre fijo del despliegue.

## No-objetivos

- No se tocan `REVIEWS_DECISION_TOKEN`, `CLAUDE_RUNNER_TOKEN`,
  `SANDBOX_CONSOLE_TOKEN` ni el resto de secretos de servicio. Autorizan a un
  proceso, no a una persona.
- No hay registro abierto. Después del primero, solo un operador crea cuentas.
- No hay correo, recuperación por enlace, SSO ni segundo factor. Quien olvida
  la contraseña y es el único operador la repone desde la máquina, con un
  comando que exige shell, no desde la web.
- No se invita, no se agrupan permisos y no aparece un rol nuevo. Siguen
  `lector` y `operador`.
- El modo de ejemplo del escritorio (datos locales, sin servidor) no crea un
  usuario.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | Los usuarios viven en Postgres, en `panel_users`, no en el documento de diales ni en Redis | Una cuenta es durable y no es un ajuste. Redis se pierde en un reinicio mal hecho; el documento de diales se publica entero y no debe llevar un hash |
| D2 | La contraseña se guarda con `scrypt` de la biblioteca estándar (`n=2**15`, `r=8`, `p=1`, sal de 16 bytes). El texto no se registra ni vuelve en ninguna respuesta | No añade una dependencia. Los parámetros caben en el hash para poder subirlos después sin migración de esquema |
| D3 | El primer alta es `POST /api/setup` y solo funciona con la tabla vacía, dentro de `LOCK TABLE panel_users`. Si otro alta ganó, responde `409` | Dos pestañas a la vez no pueden crear dos operadores |
| D4 | El primer usuario es siempre `operador`. El nombre se guarda en minúsculas, de 3 a 32 caracteres `[a-z0-9_-]`. La contraseña tiene entre 10 y 128 caracteres | Un primer `lector` dejaría el panel sin nadie que mande. El mínimo evita una clave de un carácter; no se exige mezcla de símbolos |
| D5 | `POST /api/session` deja de recibir `token`. Recibe `username` y `password`. Si no coinciden, `401` con el mismo texto tanto si el usuario no existe como si la clave está mal, y se verifica un hash falso para no delatar cuál de los dos falló | El cuerpo actual mete el secreto del despliegue en el cliente |
| D6 | La cookie `panel_session` pasa a ser el id de una fila de `panel_sessions` (32 bytes, urlsafe). Caduca a los 7 días. `DELETE /api/session` borra la fila y la cookie. La cabecera `X-Panel-Session`, si viene, lleva ese id, no una contraseña | Hoy la cookie es el secreto: quien lee el `.env` entra sin pasar por el formulario. Un id revocable no sirve en otro despliegue |
| D7 | Desaparece el modo relajado. Sin usuarios, `GET /api/session` sigue siendo `401` y `GET /api/setup` dice `{"required": true}`. Con usuarios, `required` es `false` y el alta responde `409` | El hueco de «sin secreto entra cualquiera» es el que esta iniciativa cierra |
| D8 | Se retiran `PANEL_SESSION_SECRET`, `PANEL_SESSION_USER` y `PANEL_SESSION_ROLE` del modelo, de `secrets/dev.env`, de compose y de la generación de `make up` | Si el secreto sigue existiendo, alguien lo seguirá usando de contraseña |
| D9 | Un operador, ya dentro, crea otro usuario con `POST /api/users` (`username`, `password`, `role`). No hay pantalla de gestión en esta iniciativa: el contrato queda y la pantalla va detrás | Sin el contrato, «sistema de usuarios» es una sola contraseña con otro nombre. La pantalla puede esperar; el hueco de no poder crear un segundo usuario, no |
| D10 | No se puede borrar ni degradar al último operador. No hay baja en esta iniciativa | Quedarse sin operador obliga a entrar por shell para salir |

## Diseño o contrato

```
GET  /api/setup              público. {"required": true|false}
POST /api/setup              público solo si no hay usuarios.
                             {"username", "password"} → 201 {"user", "role": "operador"}
                             y cookie. 409 si ya hay alguien. 400 si el nombre o
                             la clave no cumplen D4
POST /api/session            {"username", "password"} → 200 {"user", "role"} y cookie.
                             401 si no valen. 400 si falta un campo
GET  /api/session            igual que hoy: identidad o 401
DELETE /api/session          borra la fila y la cookie. 204
POST /api/users              operador. {"username", "password", "role"} → 201
                             {"user", "role"}. 409 si el nombre existe. 403 el lector
```

La cookie sigue siendo `HttpOnly`, `SameSite=Lax`, `Secure` si el dial publicado
`panel_public_url` es HTTPS, con `Max-Age` de 7 días. El entorno no manda: ese
campo es un dial y el proceso se queda en `http://localhost:8090` si no lee el
documento. Enmienda 2026-12-06. `require_session` y `require_command_session`
no cambian de forma: resuelven el id contra `panel_sessions` y cargan el usuario.
La defensa CSRF de los comandos se queda.

Tablas, en la migración siguiente a la última que haya:

```sql
CREATE TABLE panel_users (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username text NOT NULL,
    password_hash text NOT NULL,
    role text NOT NULL CHECK (role IN ('lector', 'operador')),
    created_at timestamptz NOT NULL
);
CREATE UNIQUE INDEX panel_users_username_lower ON panel_users (username);

CREATE TABLE panel_sessions (
    id text PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES panel_users (id),
    created_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL
);
```

`username` ya llega en minúsculas, así que el índice único no necesita
`lower()`. Una sesión caducada se trata como ausente; no hace falta un barrido
para que el `401` sea correcto.

El panel (`frontend`, CoreUI) y el escritorio (Ant) leen `GET /api/setup` al
pintar la entrada. Si `required`, el formulario es «Crear el primer usuario»
(nombre, contraseña, repetir contraseña). Si no, es «Entrar». Los dos clientes
dejan de enviar `{token}`.

Quien tenga shell y Postgres puede reponer una clave con un comando del
proyecto que pide el usuario y la contraseña nueva por stdin y escribe el hash.
No abre un puerto.

## Riesgos

- Un despliegue que ya usa el token deja de entrar en el momento del cambio.
  La primera visita muestra el alta; las cookies viejas dejan de valer. Hay que
  decirlo en Operación, no migrar el secreto a una contraseña.
- `POST /api/setup` es público mientras la tabla esté vacía. En un `make up`
  recién creado, quien llegue antes crea al operador. Es el mismo riesgo que
  hoy tiene un panel sin secreto, y se cierra en cuanto existe una fila.
- El modo relajado desaparece: los tests que llamaban a la API sin cabecera
  tienen que crear un usuario y una sesión. No se conserva un atajo.
- Quitar `PANEL_SESSION_SECRET` cambia el contrato de secretos
  ([ADR-0022](../../../adr/0022-contrato-de-secretos-declarado.md)): el `web` ya no
  puede exigir ese campo para arrancar. El fail-closed de producción pasa a ser
  «hay Postgres y, hasta que exista un usuario, solo responde el alta».

## Criterios de hecho

- Con la tabla vacía, el panel y el escritorio muestran el alta y, al enviarlo,
  entran como operador sin volver a pedir el token.
- Un segundo `POST /api/setup` recibe `409`. Dos altas concurrentes dejan una
  sola fila.
- Con usuarios, una clave mala o un nombre inexistente reciben el mismo `401`.
- La cookie no contiene la contraseña ni un valor que esté en el `.env`. Borrar
  la sesión en Postgres deja de valer esa cookie.
- `PANEL_SESSION_SECRET` ya no está en `Settings`, en compose ni en el fichero
  cifrado. `make up` no lo genera ni lo imprime.
- Un lector recibe `403` en un comando. Un operador crea otro usuario por
  `POST /api/users`.
- `make ci` y `make docs-check` pasan. Operación describe la entrada nueva y
  deja de documentar el token.

## Preguntas abiertas

1. Cerrada el 2026-12-05: el alta del segundo usuario se queda en
   `POST /api/users`, sin pantalla, como dice D9.
