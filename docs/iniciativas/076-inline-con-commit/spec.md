Última modificación: 2026-12-12 | Creado: 2026-12-12

# El inline llega a GitHub

> **Estado:** borrador

## Objetivo

Que un hallazgo con ancla se publique como comentario en línea en GitHub, y que,
cuando el VCS lo rechace, la review lo diga.

En la review del [PR 107](https://github.com/pcgarat/agent-review-langgraph/pull/107)
(`196f918`) `inlined_count` fue 0. Hay dos causas. La primera es contrato: 45 de 67
hallazgos llevan `confidence == 50` y `publish` los manda al resumen
(`build.py:2481`). La segunda es un bug: el resto, si tiene ancla, lo rechaza GitHub.

- `GithubVcs.post_inline_comment` (`adapters/github_vcs.py:278`) manda `body`,
  `path`, `line` y `side`. La API de *review comments* exige `commit_id`, y sin él
  responde 422: `"commit_id" wasn't supplied`, `"line" is not a permitted key`.
- El puerto (`ports/vcs.py:104`) no transporta el SHA, así que el adaptador no lo
  puede poner.
- Los logs del worker de esa review se perdieron (reinicio a las 08:37:32). El
  relanzamiento del mismo PR (`…:107:2b0ecb49…`, 09:21:20–09:21:29) registra 13
  inline rechazados con 422.
- El fallo es mudo: `publish` captura la excepción (`build.py:2534`), manda el
  hallazgo al resumen y el trace dice «Comentario en el PR».

## No-objetivos

- Decidir qué hallazgos van en línea. La regla de confianza 50, el tope
  `max_inline_comments` y el cupo son de la
  [071](../071-comentario-con-cupo/spec.md).
- El texto de cada comentario. Es la [072](../072-informe-del-hallazgo/spec.md).
- Cambiar cómo publica Bitbucket. Su adaptador recibe el campo nuevo y conserva
  su payload.
- Reintentar un 422. No es transitorio: un reintento daría el mismo error.

## Decisiones

1. **El puerto lleva el commit.** `VcsPort.post_inline_comment` gana
   `commit_id: str`, obligatorio y por nombre. `publish` pasa `request.head_sha`,
   que es el commit que se revisó y contra el que se resolvió el ancla.
2. **GitHub lo manda; Bitbucket lo ignora.** `GithubVcs` añade `commit_id` al
   payload. `BitbucketVcs` y los dobles de test aceptan el argumento sin cambiar lo
   que envían.
3. **Un inline rechazado se cuenta.** `publish` escribe un canal nuevo,
   `inline_failed: int`, con los inline que el VCS rechazó con un error no
   transitorio. El hallazgo sigue yendo al resumen, como hoy.
4. **El trace lo dice; el PR no.** `_publish_output` (`trace.py:592`) pinta
   «Comentario en el PR · N en línea · M rechazados por el VCS» cuando
   `inline_failed > 0`. El comentario del PR no lo menciona: el autor no puede
   hacer nada con ese dato y el operador lo ve en la ficha. *(Decidido el
   2026-12-12.)*
5. **Se implementa sin esperar a la 071, con el tope bajo.** *(Decidido el
   2026-12-12.)* Hasta que la [071](../071-comentario-con-cupo/spec.md) y la
   [073](../archivo/073-verificador-que-lee/spec.md) estén implementadas, este despliegue
   publica con `max_inline_comments = 3`. Es configuración, no código: el valor de
   fábrica no cambia. Al cerrar las dos se vuelve a mirar el tope.

## Diseño o contrato

```python
def post_inline_comment(
    self, repo: str, pr_id: int, *, path: str, line: int, body: str,
    commit_id: str, from_line: int | None = None,
) -> None: ...
```

`ReviewState` gana `inline_failed: int` (último valor). `_publish_review` lo
incrementa en el `except` no transitorio que ya existe y lo devuelve junto a
`inlined_count`. No cambia el marcador de dedupe ni el orden de publicación.

## Riesgos

- **El PR empieza a recibir comentarios en línea.** Hoy no llega ninguno a
  GitHub. Con el arreglo llegarían hasta `max_inline_comments` (20), y en el 107 eso
  habría sido ruido: 6 hallazgos reales de 65. La decisión 5 lo acota a 3.
- **Un `head_sha` que ya no es la cabeza del PR.** Si entra un commit mientras la
  review corre, GitHub acepta un `commit_id` del PR, pero el ancla puede quedar
  como *outdated*. Es el comportamiento correcto para una review de ese commit.
- **Todos los dobles del puerto cambian de firma.** Es mecánico, pero toca muchos
  tests.

## Criterios de hecho

- El payload que `GithubVcs` envía lleva `commit_id == head_sha`. Lo fija un test
  del adaptador.
- Con un VCS de test que responde 422, `inline_failed` vale 1, el hallazgo está en
  el resumen y el trace dice «1 rechazados por el VCS».
- Una review real contra un PR de GitHub publica al menos un inline. Lo comprueba
  una persona: no hay test de extremo a extremo contra GitHub.
- `max_inline_comments` vale 3 en este despliegue, y la tarea de volver a mirarlo
  está en los `todo.md` de la 071 o la 073.
- La fila de la deuda en `docs/arquitectura.md` §7 desaparece.
- `make ci` en verde, incluido `make docs-check`.

## Preguntas abiertas

Ninguna. Las dos del borrador se decidieron el 2026-12-12: decisiones 4 y 5.
