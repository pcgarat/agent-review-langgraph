Última modificación: 2026-12-07 | Creado: 2026-12-05

# Credenciales que caducan, en el escritorio

> **Estado:** implementada
>
> **Implementada:** 2026-12-07. Despliegue → Credenciales sustituye la sesión de Claude y `TWG_BBC_TOKEN`
> en caliente ([ADR-0054](../../../adr/0054-el-token-de-twg-se-sustituye-en-caliente.md)).
> CR9 se comprobó con `make up`.

El token de Claude y el de twg caducan. Hoy el primero se pega en la SPA
(`/claude`) y el segundo se rota con `make env-edit` y recreando contenedores.
El escritorio enseña «Configurado» y no deja cambiar ninguno. Meterlos en
Publicar los guardaría en Postgres y el proceso en marcha seguiría con el
viejo.

## Objetivo

Un operador abre Despliegue → Credenciales y sustituye las dos credenciales
que caducan, sin reiniciar. La sesión de Claude se prueba y se guarda como ya
hace `POST /api/claude/session`. El token de Bitbucket (`TWG_BBC_TOKEN`) se
prueba contra el repositorio publicado y, si vale, pasa a usarse en la
siguiente llamada a `twg` y en el siguiente fetch del runner. Ninguna de las
dos vuelve en la respuesta ni entra en Postgres.

## No-objetivos

- No se editan el resto de secretos: bearers internos, webhook, token de
  decisión, bot de Teams, sesión del panel, Postgres, `LLM_API_KEY`,
  `NAN_API_KEY`, `GITHUB_TOKEN`, `TWG_TOKEN`, `SANDBOX_GIT_TOKEN` ni
  `CLAUDE_GIT_TOKEN`.
- No se cifran ni se reescriben `secrets/dev.env` ni `.env`. El panel no tiene
  la llave de age.
- No se reinicia un contenedor para aplicar el token. Reiniciar
  ([046](../046-reinicio-de-un-servicio/spec.md)) arranca el mismo entorno: sin
  el fichero, el proceso seguiría con el token viejo.
- No se toca la SPA de `frontend/`. `/claude` sigue ahí.
- Un campo vacío no borra la credencial.

## Decisiones

| | Decisión | Por qué |
|---|---|---|
| D1 | Credenciales no es un dial y no entra en Publicar. Cada una tiene su acción. | [ADR-0031](../../../adr/0031-configuracion-desde-el-panel.md) ya descartó volcar el `.env`. Un secreto en `panel_config` queda en el historial. Enmienda el no-objetivo de 038 solo para estas dos. |
| D2 | La sesión de Claude reutiliza el fichero y el `POST` que ya existen. Se añade `GET /api/claude/session` con `{active}` y sin token. | El runner ya retira el fichero cuando una llamada real falla. «Guardada» es que el fichero sigue; no se promete que el token valga. |
| D3 | `TWG_BBC_TOKEN` vive, si se sustituye, en un fichero `0600` de un volumen. Lo escriben el panel; lo leen el worker y `claude-runner` en cada uso. Sin fichero, vale el entorno. | `get_settings()` está cacheado y `twg` hereda el entorno del proceso. Releer el fichero al lanzar el CLI y al hacer el fetch es lo que hace que el cambio cuente sin recrear. |
| D4 | El fichero gana al entorno mientras exista, también después de un `make env-edit`. Quitarlo es una acción aparte, «Volver al del arranque», y no toca el entorno. | Si el cifrado mandara en silencio, el operador creería que rotó y el proceso seguiría con el fichero. |
| D5 | Antes de escribir el de twg se hace el mismo `GET` al repositorio que ya usa `probar_bitbucket` cuando no hay CLI. El workspace y el repo son los diales publicados. Si faltan o el token no vale, no se escribe nada. | `web` no tiene el binario `twg` y no debe ganarlo. Guardar a ciegas deja el proceso con un token malo. |
| D6 | `CLAUDE_GIT_TOKEN`, si está puesto, sigue ganando al token de twg. | Es el override de solo lectura del fetch ([ADR-0032](../../../adr/0032-clonado-claude-con-el-token-de-vcs.md)). Esta ficha no lo cambia. |
| D7 | Un lector ve el estado y no los campos. Guardar y volver al arranque exigen operador. | Es el mismo corte que `/claude`. |
| D8 | Con `vcs_provider` github, la fila de twg no se muestra. | Este corte no rota `GITHUB_TOKEN`. |

[ADR-0054](../../../adr/0054-el-token-de-twg-se-sustituye-en-caliente.md) deja
constancia de D1 y D3: esta credencial no es un dial, no entra en Postgres y el
entorno queda como arranque.

## Diseño

La sección está en el menú Parámetros, siempre visible. No participa en el
borrador ni en `POST /config`. `?ejemplo=1` no llama al servidor.

**Sesión de Claude.** El estado sale de `session_active` sobre el fichero que
el panel ya monta. Guardar manda el token en el JSON del `POST` que ya existe:
`400` si la llamada real falla, `503` si el runner no contesta, y en los dos
casos el fichero anterior sigue. La respuesta sigue siendo `{released}`.

**Token de Bitbucket.** Volumen nuevo, montado en `web` (escritura) y en
`worker` y `claude-runner` (lectura). El fichero es una línea, modo `0600`,
escrita con temporal y `replace`. `GET` responde `{override}`: hay fichero o
no. La fila dice «Sustituido desde el escritorio» si lo hay, «El del arranque»
si no lo hay y el anuncio del worker lo trae configurado, y «Sin configurar»
si no hay ninguno. `POST` prueba y solo entonces escribe. `DELETE` borra el
fichero. Ninguna respuesta lleva el token, y un fallo de la prueba tampoco.

El worker, al lanzar `twg`, pone en el entorno del hijo el valor del fichero
si existe. `claude-runner`, en cada `POST /run`, usa ese mismo valor allí
donde hoy leería `TWG_BBC_TOKEN`. El `api` no monta el volumen: no llama a
`twg`. El arranque sigue exigiendo el secreto en el entorno; el fichero no lo
sustituye para poder arrancar.

## Riesgos

- El fichero y `secrets/dev.env` pueden divergir. Otra máquina, o este host
  sin el volumen, vuelve al token cifrado. La fila tiene que decir cuál manda.
- Un `0600` que el otro contenedor no puede leer deja el fetch con el token
  viejo y parece que guardar no hizo nada. Los tres procesos corren como el
  mismo usuario.
- La prueba de Bitbucket acepta un token que luego `twg` rechaza por sitio o
  usuario. No se escribe un segundo secreto para arreglarlo: sitio y usuario
  siguen siendo diales de arranque.

## Criterios de hecho

- Un operador guarda un token de Claude que el runner acepta y los trabajos
  aparcados por `session` vuelven a la cola. Uno que el runner rechaza no
  sustituye al que ya estaba.
- Un operador guarda un `TWG_BBC_TOKEN` que Bitbucket acepta y la siguiente
  llamada a `twg`, sin recrear el worker, lo usa. Uno rechazado no crea el
  fichero.
- «Volver al del arranque» borra solo el fichero. La llamada siguiente usa el
  entorno.
- `GET` y el anuncio de despliegue no contienen el valor. Postgres tampoco.
- Con github como proveedor, la fila de twg no está.
- Un lector no puede guardar ni borrar.
- `make test` de esta zona y `make escritorio-check` pasan.

## Preguntas abiertas

Ninguna. `LLM_API_KEY` y el token de GitHub quedan para otro corte, con el
mismo patrón, si hace falta rotarlos desde aquí.
