Última modificación: 2026-12-23 | Creado: 2026-12-22

# Plan

## Overview

Tres bloques pequeños y un cierre:

1. **El commit viaja** (decisiones 1 y 2). El puerto gana `commit_id`, `publish`
   pasa `request.head_sha` y `GithubVcs` lo pone en el payload. `TwgVcs`, el VCS
   del gold set y los dobles de test aceptan el argumento.
2. **El rechazo se cuenta** (decisiones 3 y 4). `publish` escribe
   `inline_failed` y el trace lo pinta.
3. **El motor `claude` lee el tope** (decisión 6). `build_claude_graph` recibe
   `max_inline` y el worker se lo da desde `guards.max_inline_comments`.
4. **Documentos y despliegue** (decisión 5). La fila D40 sale de la deuda, los
   documentos vivos cuentan el canal nuevo y una persona pone el tope a 3 y
   mira una review real.

## Decisiones de implementación

- **`commit_id` va detrás de `body`, por nombre y sin valor por defecto.** Un
  doble que no lo acepte rompe en el test, que es lo que se quiere: no queda
  ninguna implementación que lo pierda en silencio.
- **`inline_failed` solo cuenta el fallo de `post_inline_comment`.** Un fallo al
  resolver el ancla (`resolve_inline_anchor`) ya manda el hallazgo al resumen y
  no es un rechazo del inline: no se cuenta.
- **El tope de fábrica vive en una constante.** `DEFAULT_MAX_INLINE = 20`
  sustituye a `_CLAUDE_MAX_INLINE` y al `20` literal de `build_graph`. El worker
  lee el guard con `load_policy(settings.autonomy_policy, …)`, que ya valida el
  documento; un documento inválido falla al montar, como en el motor `llm`.
- **La ficha cuenta el rechazo también en el resumen del nodo.** `trace.py`
  añade `failed` a los conteos de `publish`, junto a `inline`, para que el
  recorrido no diga solo «0 en línea».

## Orden y dependencias

```mermaid
flowchart LR
    A[Bloque A: commit_id] --> B[Bloque B: inline_failed]
    C[Bloque C: tope en claude] --> D[Bloque D: documentos y despliegue]
    B --> D
```

A y C son independientes. B toca el mismo `except` que A deja en su sitio, así
que va después.

## Checkpoints

- **A.** El test del adaptador fija `commit_id == head_sha` en el payload y
  `make test` está en verde con todos los dobles al día.
- **B.** Con un VCS que responde 422, `inline_failed == 1`, el hallazgo está en
  el resumen y el trace dice «1 rechazados por el VCS».
- **C.** Un test del grafo `claude` con `max_inline=1` publica un inline y manda
  el resto al resumen.
- **D.** `make ci` en verde; la spec pasa a `implementada` cuando la persona
  confirma el inline real.

## Riesgos

- **Dobles de test que aceptan `**kwargs`.** No rompen al cambiar la firma, pero
  tampoco comprueban nada. El test de `publish` comprueba el `commit_id` que
  recibe el doble.
- **El tope de 3 depende de que alguien lo publique.** Es una tarea humana
  (IC9); hasta entonces, el despliegue publica hasta 20 inline.
