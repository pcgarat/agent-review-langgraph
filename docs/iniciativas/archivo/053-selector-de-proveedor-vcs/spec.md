Última modificación: 2026-12-31 | Creado: 2026-12-07

# Selector de proveedor en Repositorio

> **Estado:** implementada
>
> **Implementada:** 2026-12-07. Proveedor y token en Repositorio, `web`
> `GET /api/stack/pending` y el aviso con reinicio en el panel de cambios. La
> prueba en un stack real (H1) la dio por hecha el operador al cerrarla.
>
> **Aprobada:** 2026-12-07, con las tres propuestas de «Preguntas abiertas» y el
> aviso de reinicio en el panel de cambios (D9–D12), que pidió quien la aprobó.

En Despliegue → Repositorio no se puede elegir entre Bitbucket y GitHub. El
proveedor es `VCS_PROVIDER`, una variable de `data/stack.env` que solo se edita
en Arranque. Allí aparece como un campo de contraseña de texto libre («twg o
github»), sin el valor a la vista y sin validar. La sección filtra los diales por
el proveedor que **anuncia el worker** (`selectedProvider` en
`escritorio/src/config/deployment.ts`). Como el valor por defecto es `twg`, los
diales de GitHub (`github_owner`, `github_repo`, `github_api_url`) no se ven
nunca hasta que el stack ya corre con `github`. Esto es un círculo. Los tokens
(`GITHUB_TOKEN`, `TWG_BBC_TOKEN`) tampoco están en Repositorio, solo en Arranque.

Además, nada le dice al operador qué servidor tiene que reiniciar después de
publicar un dial que «cuenta al volver a arrancar», ni le da el botón para
hacerlo.

## Objetivo

En Despliegue → Repositorio, el operador:

1. Elige **Bitbucket** o **GitHub** con un selector arriba de la sección.
2. Ve y edita, debajo, todo lo de ese proveedor: identidad del repo, API o
   sitio, usuario y **token**.

Y en el panel de cambios sin publicar (a la derecha):

3. Ve qué servidores habrá que reiniciar cuando cambia un dato que solo cuenta
   al arrancar. Una vez publicado o guardado ese dato, tiene un botón que los
   reinicia.

## No-objetivos

- `vcs_provider` no pasa a ser un dial de Postgres: sigue en el entorno. Lo leen
  al arrancar el worker, la API, el runner de Claude y el sandbox.
- No hay sustitución en caliente del token de GitHub. La de Bitbucket
  ([047](../047-credenciales-que-caducan/spec.md)) se queda en
  Credenciales, sin cambios.
- No se prueba el token de GitHub contra la API al guardarlo.
- Un mismo despliegue no revisa dos proveedores a la vez.
- `TWG_TOKEN`, `CLAUDE_GIT_TOKEN` y `SANDBOX_GIT_TOKEN` se quedan en Arranque.
- El botón no reinicia `web`: es el proceso que contesta al botón
  ([ADR-0052](../../../adr/0052-reinicio-de-un-servicio.md)). El aviso dice
  cómo hacerlo a mano.

## Decisiones

| # | Decisión | Por qué |
|---|---|---|
| D1 | Arriba de Repositorio va un bloque **Proveedor** con un `Segmented` de dos opciones: Bitbucket (`twg`) y GitHub (`github`). Al guardarlo, escribe `VCS_PROVIDER` en `data/stack.env` con el `POST /api/stack/env` que ya existe. *(Enmienda 2026-12-14: lo escribe «Publicar», ver D8.)* | Es donde el operador lo busca. El valor sigue viviendo en el mismo fichero. |
| D2 | La sección filtra los diales por el proveedor **guardado** en `data/stack.env`, no por el anunciado. Sin fichero legible, filtra por el anunciado. Si tampoco hay anuncio, enseña los dos bloques, como hoy. | Rompe el círculo: se puede preparar GitHub antes de arrancar con GitHub. |
| D3 | Si el guardado no coincide con el anunciado, el bloque Proveedor lo dice en una línea («En marcha: Bitbucket»). El botón para aplicarlo es el del panel de cambios (D10). | Un solo sitio para reiniciar. |
| D4 | Cada bloque de proveedor lleva su token como fila de contraseña: GitHub → `GITHUB_TOKEN`; Bitbucket → `TWG_BBC_TOKEN`. Etiqueta «Puesto» o «Vacío», nunca el valor. Un campo vacío no cambia lo guardado. | Es lo que faltaba para dejar GitHub configurado desde una pantalla. |
| D5 | `VCS_PROVIDER`, `GITHUB_TOKEN` y `TWG_BBC_TOKEN` salen de la lista de Arranque. Cada `StackField` declara su sección (`arranque` o `repositorio`) y el escritorio pinta cada una en la suya. | Una información vive en un sitio. |
| D6 | `GET /api/stack/env` devuelve también `value` en los campos con `secret: false`, y añade `section`. Un secreto sigue sin viajar. A un lector solo le llega el `value` de los campos con `choices` (`VCS_PROVIDER`). *(Enmienda 2026-12-07, de la revisión.)* *(Enmienda 2026-12-31: de un secreto viaja a un operador su final, `tail`; [090](../../090-analista-desde-el-escritorio/todo.md) AN23.)* | El selector tiene que saber qué hay guardado. |
| D7 | `POST /api/stack/env` rechaza con `400` un `VCS_PROVIDER` que no sea `twg` ni `github`. Hoy acepta cualquier texto y el stack no arranca. | Mismo conjunto que valida `settings.py` (`_VCS_PROVIDERS`). |
| D8 | Repositorio tiene dos formas de guardar. Los diales (cuenta, repositorio, API…) se **publican** con el resto de diales. El proveedor y el token se **guardan** en `data/stack.env` con un botón Guardar propio del bloque, como en Arranque. El texto de pie de la sección lo explica. *(Enmienda 2026-12-14: el bloque ya no tiene botón. El proveedor y el token salen en el panel de cambios como «Repositorio · data/stack.env», y «Publicar» los escribe en `data/stack.env` antes de publicar los diales; si esa escritura falla, no publica nada. «Descartar» y «Deshacer» también los quitan. Siguen siendo almacenes distintos: el token nunca entra en `panel_config`. Motivo: con un botón aparte, cambiar el selector y salir por «Publicar» perdía el cambio sin avisar.)* | Son almacenes distintos (Postgres y fichero), y el secreto no puede entrar en el historial de `panel_config`. |
| D9 | Cada dial que solo cuenta al arrancar declara en `settings.py` qué servicios lo leen (`Dial(..., restart={"worker"})`). `GET /api/config` lo manda como `startup: {dial: [servicios]}`. | Una sola fuente. Con ella, el panel avisa antes de publicar. |
| D10 | Lo que hay que reiniciar lo calcula el servidor, no la memoria del navegador ([ADR-0059](../../../adr/0059-reinicio-pendiente-calculado.md)). Un servicio tiene reinicio pendiente por un **dial** si el valor publicado hoy de un dial que lee no es el que estaba publicado cuando arrancó: un cambio deshecho no pide nada. *(Enmienda 2026-12-07, de la revisión: antes contaba cualquier publicación posterior al arranque que cambiara el dial.)* Lo tiene por el **entorno** si una variable de su contenedor ya no coincide con la que daría Compose hoy, por ejemplo tras guardar `VCS_PROVIDER`. | Sobrevive a recargar la página, a otro operador y a un reinicio hecho a mano. |
| D11 | El panel de cambios aparece si hay cambios sin publicar **o** reinicios pendientes. Antes de publicar dice «Al publicar habrá que reiniciar: worker». Con algo pendiente dice qué servidores y por qué dato, con un botón **Reiniciar**. | Es lo que se pidió al aprobar la spec. |
| D12 | El botón hace lo mínimo para cada servicio. Si alguno tiene el entorno cambiado, primero lanza «Arrancar el resto», porque `docker restart` conserva el entorno viejo. `compose up` recrea solo los cambiados. Después reinicia (`POST /api/stack/{servicio}/restart`) los que solo tienen diales y no se recrearon. `web` no se reinicia desde el botón: el aviso da la orden. Solo el operador lo pulsa. | Un dial se relee al reiniciar, pero una variable de entorno solo al recrear. |
| D13 | `web` y `api` dejan de fijar el repo esperado al arrancar. `web` toma en cada lanzamiento el `VCS_PROVIDER` que anuncia el worker en marcha (sin anuncio, el de `data/stack.env`) y la identidad de lo publicado. *(Enmienda 2026-12-07, de la revisión: con solo el fichero, `web` encolaba una URL de GitHub que el worker, aún en `twg`, rechazaría.)* `api` usa lo publicado en `_verify_repo`. | Hoy `web` no recibe `VCS_PROVIDER` y compara siempre con Bitbucket, y `api` compara con un entorno donde la identidad nunca está. Con GitHub, el lanzamiento desde el panel fallaría. |

## Diseño o contrato

```
Despliegue → Repositorio
┌ Proveedor ─────────────────────────────────────────┐
│ [ Bitbucket | GitHub ]   En marcha: Bitbucket [Guardar] │
│ Token de GitHub   GITHUB_TOKEN  Puesto [•••••••]        │  ← stack.env
└─────────────────────────────────────────────────────┘
┌ GitHub ─────────────────────────────────────────────┐
│ Cuenta de GitHub        github_owner     [acme    ] │  ← dial (Publicar)
│ Repositorio de GitHub   github_repo      [reviews ] │
│ API de GitHub           github_api_url   [https://…]│
└─────────────────────────────────────────────────────┘

Panel de cambios
┌ Sin publicar · 1 cambio      [Descartar] [Publicar] ┐
│ ⚠ Hay que reiniciar                                  │
│   worker: Repositorio de GitHub, VCS_PROVIDER         │
│   web: Nivel de log (docker compose restart web)     │
│                                       [Reiniciar]   │
└──────────────────────────────────────────────────────┘
```

`GET /api/stack/env`, cada campo:

```json
{"name": "VCS_PROVIDER", "title": "Proveedor", "help": "…", "section": "repositorio",
 "generated": false, "secret": false, "set": true, "value": "github"}
```

`POST /api/stack/env` con `{"values": {"VCS_PROVIDER": "bitbucket"}}` → `400`.

`GET /api/stack/pending` (operador y lector) → `200`:

```json
{"available": true,
 "services": [
   {"name": "worker", "action": "recreate", "restartable": true,
    "reasons": [{"kind": "env", "name": "VCS_PROVIDER"},
                {"kind": "dial", "name": "github_repo"}]}]}
```

`action` es `recreate` si hay alguna razón `env` y `restart` si solo hay diales.
Sin `stack-status`, `available: false` y la lista vacía. El valor de una
variable nunca viaja: solo su nombre. `stack-status` añade
`GET /stack/pending` → `{available, services: [{name, started_at, env: [claves]}]}`.

## Riesgos

- **`compose config` lleva los secretos interpolados.** `stack-status` ya lo
  ejecuta al arrancar. La comparación se hace en memoria y solo sale el nombre
  de la clave. No entra en el log.
- **Coste de la consulta.** `compose config` más una inspección por contenedor
  tarda alrededor de un segundo. El panel no la pide en cada sondeo: la pide al
  cargar, tras publicar, guardar o reiniciar, y cada 30 s mientras el panel
  enseña algo pendiente.
- **Dos botones en una misma sección.** Publicar y Guardar conviven. Si el
  texto no es claro, el operador puede creer que Publicar guarda el token.
  *(Enmienda 2026-12-14: ya no hay dos botones; ver D8.)*
- **Reloj.** El arranque viene de Docker y la publicación, de Postgres. Si los
  relojes no coinciden, el aviso puede tardar en desaparecer o no salir. En un
  mismo host comparten reloj.

## Criterios de hecho

- Con el stack parado y `VCS_PROVIDER=twg`, el operador elige GitHub, guarda,
  rellena cuenta, repositorio y token, publica y pulsa Reiniciar. El worker
  anuncia `github` y el aviso desaparece.
- Publicar un dial de arranque deja el aviso con los servicios que lo leen.
  Reiniciarlos lo quita, también si se reinician a mano.
- El lector ve el aviso y el selector, pero no puede pulsar los botones.
- `GET /api/stack/env` nunca devuelve el valor de un secreto, y
  `GET /api/stack/pending` nunca devuelve el valor de una variable (tests).
- `POST /api/stack/env` con un proveedor desconocido responde `400` (test).
- Arranque ya no lista `VCS_PROVIDER`, `GITHUB_TOKEN` ni `TWG_BBC_TOKEN`.
- Lanzar desde el panel una URL de GitHub con `VCS_PROVIDER=github` no la
  rechaza por ser de otro repo (test).
- `docs/operacion.md` §1, §2 y §5 describen el resultado. `make ci` en verde.

## Preguntas abiertas

Ninguna. Las tres del borrador se cerraron al aprobarla:

1. Sin sustitución en caliente del token de GitHub.
2. Al cambiar de proveedor no se arranca nada solo: avisa y ofrece el botón.
3. `TWG_TOKEN` y los tokens de clonado se quedan en Arranque.
