Última modificación: 2026-12-31 | Creado: 2026-12-31

# 099 — Plan

## Overview

Dos frentes que no tocan los mismos ficheros, y una medida común que decide qué se queda:

- **A. Profundidad.** El suelo en código de la spec (D1–D5).
- **B. Verificador.** Medir lo que publica, cambiar lo que falla y volver a medir.

## Lo que dice el diagnóstico

Sale de reproducir las grabaciones de los siete casos, sin gastar. Mira lo que llega al PR, no lo
fundido:

| Qué pasa | Dónde se ve | Qué lo causa |
|---|---|---|
| Se publican falsos confirmados | 5 de los 8 falsos del grafo | El verificador inventa la entrada: `texto(2**60 + 1)`, una lista vacía sin llamador. Su motivo dice «sin llamadores» y aun así confirma un fallo |
| Se publican falsos que nadie miró | 2 de los 8 | Son `P3`, y el umbral del verificador acaba en `P2` |
| Un defecto cierto baja un escalón | `descuento-doble` y `reserva-sin-libre` en `m-pedido` | Confirma con citas buenas, pero el escenario no trae las tres partes. El `impact` y las citas se vuelven a pedir; el escenario, no |
| Se pierden defectos | 2 de 7 en `l-nomina` | La profundidad `focused`. El verificador no refutó ningún defecto etiquetado |

La hipótesis de la spec (refuta la frase y con ella el defecto) no aparece en el gold set. Solo se
puede ver en el PR 137, así que ahí se mide.

## Decisiones de implementación

- **P1. Manda lo publicado.** Defectos esperados que salen en el PR, falsos que salen en el PR y
  cuántos cambian entre pasadas. `traps_refuted` no vale para esto: no cuenta lo que se retiene
  por `impact`.
- **P2. Entradas fijas, verificador en vivo.** Personas, orquestador y agrupador se reproducen de
  la grabación. Así la diferencia es del verificador. Tres pasadas por lado como mínimo.
- **P3. Lo mecánico, en código.** Lo que se puede comprobar sin modelo se comprueba en el nodo o
  en el adaptador, no se pide por favor en la guía.
- **P4. Casos de validación que no ha visto quien escribe la guía.** Los siete visibles sirven
  para encontrar el fallo y no para demostrar que está arreglado. El segundo agente escribe casos
  nuevos fuera del repo, y solo se corren con la candidata ya cerrada.
- **P5. Lo que no mejora se tira.** Una diferencia menor que el ruido no se queda, salvo que sea
  la corrección de un error comprobable por test.

## Orden y dependencias

1. Medida base del verificador (B) y suelo de profundidad (A), en paralelo.
2. Cambios del verificador, uno a uno, contra la base. Casos de validación, en paralelo.
3. Validación con los casos nuevos y con el PR 137.
4. Regrabar los siete casos, una sola vez, con A y B juntos.
5. Documentos vivos, ADR y comprobaciones.

Las medidas en vivo comparten proveedor y límite de llamadas: van con un cerrojo, nunca a la vez.

## Checkpoints

- Tras 1: hay cifras base con su ruido.
- Tras 2: hay una candidata cerrada; no se toca después de ver la validación.
- Tras 3: se decide qué se queda.
- Tras 5: `make ci` en verde y una tabla de antes y después.

## Riesgos

- **Sobreajuste.** Es el principal. P4 lo limita y no lo elimina: son casos sintéticos.
- **Retener de más.** Pedir quién da la entrada puede esconder un fallo real en una función que
  todavía no tiene llamador. Se mide contando defectos esperados que dejan de salir.
- **Ruido.** Con siete casos, un falso arriba o abajo no significa nada. Se suman pasadas.
