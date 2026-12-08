Última modificación: 2026-12-08 | Creado: 2026-12-07

# La ficha de una review enseña la ejecución

> **Estado:** implementada
>
> **Implementada:** 2026-12-08. La ficha vive en `escritorio/src/panels/desk/`.
> La PR #86 está en `main`.

La petición del 2026-12-07: en una review, quitar las instrucciones de las
personas del panel y enseñar el coste y las cifras de la ejecución, o la
salida del nodo elegido. Guardar los tokens de cada nodo. Pintar el grafo con
el que se lanzó, y apagar el nodo al que no se llamó.

## Objetivo

Quien abre una review ve lo que pasó, no el texto que iban a recibir los
modelos. Sin nodo elegido, el panel derecho es la review. Con un nodo, solo
ese nodo. El grafo es el de aquel arranque.

## No-objetivos

- No hay precio en dinero: el registro no lo declara. El gasto es el de tokens.
- No se reescribe el diario ni la bandeja.
- La pantalla de lanzar, antes de que exista una ejecución, sigue enseñando el
  plan de herramientas de un nodo.
- Un hilo anterior a este cambio no recupera tokens que nadie escribió. El
  revisor sí: el recorrido lee `tokens_spent` si no hay `node_tokens`.

## Decisiones

| Id | Decisión |
|---|---|
| D1 | El panel derecho de una review no pinta `node_prompts` ni el plan de herramientas. Sin nodo: gasto, inicio, URL, rama, duración, lecturas, hallazgos y reintentos. Con nodo: cifras, lecturas, gasto y salida. |
| D2 | `node_tokens` guarda el gasto por nodo. El verificador también entra en `tokens_spent`. El fix no: su presupuesto es otro. [ADR-0062](../../../adr/0062-ficha-de-la-review.md). |
| D3 | `scope` copia al estado la forma del grafo, la URL y la rama. La ficha pinta esa forma. Un nodo no llamado se ve apagado. Sin forma, el mapa del motor. |

> Enmienda 2026-12-08. [062](../062-acceso-del-nodo/spec.md) vuelve a enseñar,
> en el nodo elegido, las herramientas y el sandbox. Las instrucciones siguen
> fuera. El criterio que prohibía la lista de herramientas queda sustituido.

## Diseño

`scope` llama a `get_pull_request` y escribe `pr_url`, `source_branch` y
`graph_shape`. `reviewer`, `verify` y `fix_dispatch` escriben `node_tokens`
cuando el gasto es mayor que cero. `read_trace` copia todo eso al recorrido,
con un texto acotado de la salida de cada paso. El escritorio lo pinta; no
vuelve a pedir la review para el nodo.

## Riesgos

- `scope` hace una lectura más del PR. Si el VCS falla, el nodo reintenta, igual
  que con el diff.
- La salida acotada puede cortar una lista larga de hallazgos. El tope es 4000
  caracteres.
- El gasto mostrado puede superar el tope de la review cuando hubo fix. La
  ficha los enseña por separado.

## Criterios de hecho

- Una review con un revisor que gastó tokens enseña ese número en el nodo y en
  el total.
- El verificador deja los suyos en `verify`.
- El grafo de la ficha es el `graph_shape` guardado. Un nodo ausente del
  recorrido se ve apagado.
- El panel derecho no muestra las instrucciones. Las herramientas y el sandbox
  del nodo los añade [062](../062-acceso-del-nodo/spec.md) (enmienda 2026-12-08).

## Preguntas abiertas

Ninguna.
