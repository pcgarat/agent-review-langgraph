Última modificación: 2026-12-12 | Creado: 2026-12-12

# El defecto anclado es un hallazgo

> **Estado:** implementada
>
> **Implementada:** 2026-12-12. La regla vive en `_cola` y en el parche A3 de
> `src/agent_review/prompt_assembly.py`. `scripts/eval.py` traduce un
> `FingerprintMismatch` a salida 2 y a la línea `medida invalida`. Las PRs
> #105 y #106 están en `main`. El replay del 2026-12-12 acierta 12 de 13:
> entra `token-en-bitacora`; `transferencia-no-rastreada` se publica en
> `politica.py:5`.

## Objetivo

Que un defecto cuyo fichero, línea y resultado incorrecto están en el mensaje
salga como hallazgo. El alcance que no se pudo leer (quién persiste, quién
llama) se queda en `residual_risks`, al lado, y no ocupa su sitio.

El *replay* de fábrica del 2026-12-11 deja fuera `token-en-bitacora` (P0) y
`transferencia-no-rastreada` (P1) después de haberlos escrito en
`residual_risks`. La guía supone una síntesis que este grafo no ejecuta, y el
presupuesto pedía no adivinar. La decisión está en
[ADR-0070](../../../adr/0070-el-defecto-anclado-es-hallazgo.md).

## No-objetivos

- Interpretar la prosa de `residual_risks` o añadir otro array de hallazgos.
- Reescribir la guía de `correctness` contra los casos del *gold set*.
- Cambiar `llm_diff_strategy`, el lote, el verificador o el roster.
- Medir `l-nomina`. Sin herramientas, un `ajeno` no se ve
  ([ADR-0069](../../../adr/0069-el-fichero-que-el-diff-no-toca.md)).
- Dar por subido el recall antes de una grabación nueva.

## Decisiones

1. La cola del contrato y el parche de presupuesto dicen la misma regla. La
   cola manda si la guía choca.
2. La skill no se edita.
3. Las grabaciones anteriores al texto nuevo no se reutilizan. `make eval`
   aborta hasta `make eval RECORD=1`.

## Diseño o contrato

Sin herramientas, el presupuesto pide emitir el hallazgo cuando el mensaje
permite nombrar fichero, línea y resultado incorrecto, y reservar
`residual_risks` para lo que no se puede anclar. Con herramientas, un llamador
aún no leído no degrada un defecto ya visto.

La cola, en español, repite las tres frases: el defecto anclado es un
hallazgo; no hay un pase que promueva la nota; la confianza 50 no la convierte
en nota. `context_scope` sigue siendo el sitio del alcance no leído.

`scripts/eval.py` traduce un `FingerprintMismatch` a salida 2 y a la línea
`medida invalida`, el mismo borde que un lote de *replay* sin revisar. No es
un recall.

## Riesgos

- El modelo puede seguir aparcando el defecto. Entonces hace falta el array
  estructurado que el ADR deja aparcado, no un parser de frases.
- La regrabación puede publicar trampas que hoy están solo en la nota. Hay
  que etiquetarlas antes de dar la grabación por buena.
- Sin `LLM_API_KEY` el *replay* queda abortado y la guardia no da un recall.

## Criterios de hecho

- El sistema ensamblado, con y sin herramientas, lleva la regla, y el texto
  viejo («name what you could not check») no está.
- Un *replay* de un `recorded.json` anterior aborta por *fingerprint*.
- Tras `make eval RECORD=1`, se juzga de nuevo cada hallazgo publicado sin
  etiqueta, y se mira si `token-en-bitacora` y `transferencia-no-rastreada`
  entran en `findings`.

Enmienda 2026-12-12. La regrabación acierta 12 de 13. `token-en-bitacora`
entra. `transferencia-no-rastreada` se publica en `politica.py:5` y no casa
`transferencia.py:30`; el ancla no se mueve
([ADR-0025](../../../adr/0025-matcher-del-gold-set-mide-el-defecto.md)). No queda
ningún hallazgo sin etiqueta. No se abre el array.

## Preguntas abiertas

Ninguna. La regrabación no deja los dos fuera: `token-en-bitacora` entra y
`transferencia-no-rastreada` se publica en otro fichero. El array no se abre.
