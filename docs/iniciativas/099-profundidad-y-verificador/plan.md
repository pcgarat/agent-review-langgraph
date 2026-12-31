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

## Lo que ha dado la medida

Verificador en vivo sobre entradas grabadas, contra el de `main`. Cuenta lo que llegaría al PR. Tres
pasadas por celda; cuatro para la candidata en el gold set.

| Dónde | Defectos publicados | Falsos publicados | Tokens del verificador |
|---|---|---|---|
| Gold set, grabación completa (7 casos, 24 defectos) | 22,7 → 22,8 | 9,0 → 5,8 | 0,35 → 0,46 M |
| Gold set, grafo (6 casos, 17 defectos) | 17,0 → 16,8 | 10,5 → 6,0 | 0,25 → 0,31 M |
| **Casos nuevos**, grafo (5 casos, 20 defectos) | 18 → 18 | 4,3 → 2,7 | 0,19 → 0,25 M |
| **Casos nuevos**, con falsos sembrados (5 casos, 20 defectos) | 20 → 20 | 7,0 → 3,0 | 0,30 → 0,40 M |
| PR 137, por review (4 defectos en `c799729`, ninguno en `335da61`) | 1,7 → 2,0 en `c799729` | 6,0 → 3,3 | 0,29 → 0,41 M |

- **Los casos nuevos son la prueba.** Los escribió otro agente, no quien escribía la guía, y solo se
  corrieron con la candidata ya cerrada.
- **El ruido.** Dos tandas del mismo código dieron 5,3 falsos las dos, con una desviación de 1,1.
- **De los 0,25 defectos que faltan en el grafo,** el hallazgo salió publicado con el título
  corregido y el examen de entonces no lo reconocía. En la completa sí se perdió uno, una vez de
  cuatro (`descuento-ignorado`).
- **`l-nomina` no entra en la fila del grafo:** su grabación era parcial y el suelo la caduca.
- **Lo que se probó y se retiró:** más pistas de temas protegidos en español (marcaban de más) y un
  título libre, que servía para cambiar un hallazgo falso por otro.

**La oscilación no mejora de forma clara.** De una pasada a otra cambian de destino el 14 % de los
hallazgos en el PR 137 con el código de antes y el 15 % con el nuevo; en el gold set, el 21 % los
dos; en los casos nuevos baja del 14 % al 7 %. Ningún defecto etiquetado se refutó en ninguna medida.

**La review entera, grabada una sola vez,** publica 22 de 24 defectos y 8 falsos en el grafo (antes, 22 y
9), y 24 de 24 con 5 falsos en la completa (antes, 23 y 8). Es una pasada: vale para ver que nada se ha
roto, no para medir. En `l-nomina` el examen cuenta 5 de 7 y salen 6: `proyeccion-pierde-el-mes` está
publicado con las palabras de otra persona, que su etiqueta no reconoce. El que falta,
`cuota-por-diez-mil`, no lo señaló nadie.

Lo que sigue saliendo mal:

- En el PR 137, los avisos de carrera y el commit fallido tras promover se confirman casi siempre. El
  segundo es así a propósito, pero lo dice una spec que el verificador no abre.
- «El push sin upstream sube toda la historia» esconde un defecto cierto, y el revisor lo cuenta como
  algo que no pasa. Refutarlo es correcto con lo que dice.
- `caducados` y «línea caducada se salta», en `l-despensa`, parecen defectos sin etiqueta. No se han
  tocado las etiquetas.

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
