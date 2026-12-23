Última modificación: 2026-12-23 | Creado: 2026-12-22

# Todo

## Bloque A — El commit viaja

- [x] **IC1** `VcsPort.post_inline_comment` gana `commit_id: str` por nombre;
      `publish` pasa `request.head_sha`.
- [x] **IC2** `GithubVcs` manda `commit_id` en el payload; test del adaptador.
- [x] **IC3** `TwgVcs`, el VCS del gold set, el harness de eval y los dobles de
      test aceptan `commit_id` sin cambiar lo que envían.

**Checkpoint A.** `make test` en verde.

## Bloque B — El rechazo se cuenta

- [x] **IC4** `ReviewState.inline_failed`; `_publish_review` lo cuenta en el
      `except` no transitorio de `post_inline_comment` y lo devuelve.
- [x] **IC5** `trace.py`: «· M rechazados por el VCS» en `_publish_output` y
      `failed` en los conteos del nodo, que pinta la ficha del escritorio. Test
      con un VCS que responde 422.

**Checkpoint B.** `inline_failed == 1`, el hallazgo en el resumen y la ficha lo
dice.

## Bloque C — El motor `claude` lee el tope

- [x] **IC6** `DEFAULT_MAX_INLINE`; `build_claude_graph(max_inline=…)` y el
      worker se lo pasa desde `guards.max_inline_comments`. Test.

**Checkpoint C.** `make ci` en verde.

## Bloque E — Lo que encontró la revisión del cambio

- [x] **IC11** `GithubVcs.post_inline_comment` no publica si la cabeza del PR ya
      no es `commit_id` (decisión 7). Test del adaptador.
- [x] **IC12** Publicar la política valida `guards.max_inline_comments` (entero
      no negativo). Test y `docs/operacion.md` §2.

## Bloque D — Documentos y despliegue

- [x] **IC7** `docs/arquitectura.md`: fila de `publish` (§3), canal
      `inline_failed` (§4), sin la fila D40 (§7) y estado (§6). Índice de
      iniciativas.
- [x] **IC8** `docs/edu/11-recorrido-de-una-review.md` si nombra los canales de
      `publish`.
- [x] **IC9** *(Humana.)* Publicar `guards.max_inline_comments: 3` en el dial
      `autonomy_policy` del despliegue. Volver a mirarlo es la CU13 de la
      [071](../../071-comentario-con-cupo/todo.md).
- [x] **IC10** *(Humana.)* Una review real contra un PR de GitHub publica al menos
      un inline.

**Checkpoint D.** Spec `implementada`, índice al día y `make docs-check` en verde.
