Última modificación: 2026-12-28 | Creado: 2026-12-27

# Plan: un hallazgo repetido no es una falsa alarma

## Overview

Primero cambia el recuento, sin tocar etiquetas, y se comprueba contra los números que ya
están medidos en la [spec](spec.md). Después se revisan las etiquetas, caso a caso. Al
final se enseña en el escritorio y se documenta. Todo se prueba reproduciendo las
grabaciones: no hay llamadas al modelo. Las tareas están en el [todo](todo.md).

## Decisiones de implementación

- **La clasificación vive en `match()`.** `MatchResult` gana `repeated` y
  `must_not_repeated`, y `unmatched` se queda solo con lo que no casa nada. Así `measure`,
  `_fps`, `_moment`, `_by_role` y el examen heredan la regla sin repetirla.
- **La clase la da `label_kind()`,** que ya rechaza el hallazgo ambiguo. No se escribe un
  segundo matcher.
- **`Report.unmatched` pierde los repetidos** y el informe gana `repeated` con sus `id`: el
  fallo de CI tiene que decir qué hallazgo se movió. El mensaje «N hallazgo(s)
  publicado(s)» de `eval_jobs` suma hoy `matched` y `unmatched`; pasa a leer
  `counts["published"]`.
- **La causa `ancla` no cambia.** `attribute()` busca en `unmatched` una etiqueta perdida
  señalada en otro sitio. Un repetido puede nombrar además otro defecto, perdido, lejos de
  su línea, así que sacarlo de `unmatched` sí le quitaría esa pista. Por eso `attribute()`
  recibe todo lo que quedó sin atribuir (`MatchResult.unattributed`); un test lo fija.
  *(Corregido el 2026-12-27: el plan decía que no podía pasar.)*
- **La versión del criterio es una constante del harness,** guardada como campo de
  `Report`. Un informe sin el campo es de la versión 1. `_report_from` lo recibe solo, pero
  `_load_report` enumera los campos y hay que añadirlo.
- **`compare()` sigue devolviendo un `Verdict`.** El motivo lo pone quien llama:
  `compare_runs` ya tiene `reason` y la consola lo imprime.
- **La suma por persona pasa por `eval_runs.aggregate_by_role`,** que también sirve
  corridas viejas: un contador ausente se enseña como «—», no como 0.
- **Los bloques A y B van en el mismo PR.** Las etiquetas también mueven el recall, y con
  un solo salto de versión no quedan medidas a medio camino.

## Orden y dependencias

```mermaid
flowchart LR
    P["088 cerrada"] --> A["A · recuento"]
    A --> B["B · etiquetas"]
    B --> C["C · escritorio<br/>y documentación"]
    B --> D["D · apartados<br/>(una persona)"]
    C --> J["juez de la 090"]
    D --> J
```

- La 088 cierra antes porque toca los mismos ficheros. También tiene que estar en un commit
  la reescritura de la ayuda de Evaluaciones, que cambia las páginas del bloque C.
- D no bloquea el cierre de C, pero sí el `juez`: con etiquetas estrechas, los apartados
  darían por perdidos defectos encontrados.

## Checkpoints

- **A.** Las grabaciones de hoy dan los números de «Lo medido»: 67 falsos y 17 P0/P1 sin
  anotar en `grafo`; 62 y 19 en `completa`. El recall no se mueve.
- **B.** La `completa` de `l-nomina` encuentra 7 de 7, la de `s-reintento` pasa, y los cinco
  casos con trampas siguen suspendiendo.
- **C.** «Repetidos» se ve en la medición y en «Por revisor», y comparar con una corrida
  vieja dice que el criterio es otro.
- **D.** Los apartados están revisados y vueltos a cargar. Pasó a la
  [090](../../090-analista-desde-el-escritorio/todo.md) como AN21.

## Riesgos

- **Que un número de «Lo medido» no salga en A.** Se midió con etiquetas y grabaciones del
  2026-12-27. Si cambian antes de empezar, se vuelve a medir y se anota en la spec; no se
  ajusta el código para que cuadre.
- **Que un fragmento nuevo vuelva ambiguo un caso.** La medida falla con los dos `id`; se
  busca otro fragmento, no se quita la comprobación.
- **Que un test fije las cifras viejas.** Se actualiza en el commit que las cambia, con el
  antes y el después en el mensaje.
