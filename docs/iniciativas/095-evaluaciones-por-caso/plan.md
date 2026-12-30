Última modificación: 2026-12-31 | Creado: 2026-12-28

# Plan: Evaluaciones por caso y por medición

## Overview

Tres cortes, cada uno con su PR y útil por sí solo. El primero cambia la estructura sin
tocar cómo se escribe una grabación. El segundo hace oficial un grupo con un solo commit.
El tercero enseña el historial. Las tareas están en el [todo](todo.md); el porqué, en la
[spec](spec.md).

## Decisiones de implementación

- **La huella de la grabación es el SHA-256 de los bytes de `dump()`,** los mismos que se
  escriben en el caso. Así coincide entre el fichero, la provisional de Postgres y una
  versión de git. Va en una columna nueva de `eval_run_cases`, vacía en las mediciones de
  antes y en las que no guardan ni leen una grabación (D15).
- **«Última medición válida con las oficiales» se decide en un sitio.** Una función del
  almacén de mediciones: modo `replay`, `recording: versionada`, la celda de esa
  configuración y sin `invalid`. La usan la lista, la página de caso y la comparación.
- **«Sin decidir» también.** Una función de `eval_recordings` aplica la regla de D8, con la
  fecha de la oficial que da la 093 (`official`). La usan la lista y el aviso.
- **La comparación reutiliza `compare_runs()`** con la celda del caso. No hay un veredicto
  nuevo ni mide `web` (D5).
- **`CaseCard` se compone de piezas que ya existen.** La ficha de la provisional se saca de
  `CandidateCard` a un componente sin panel, y el formulario, de `GoldsetCard` a
  `MeasureDrawer`. Se mueven con sus tests antes de cambiar nada.
- **El panel de caso copia a Review:** id fijo `case` que cambia de parámetros y pestañas
  `case:<nombre>` al abrir aparte. Las pestañas fijas del puesto no cambian: `case` se
  puede cerrar.
- **No sube `LAYOUT_SCHEMA_VERSION`.** `dockIsUsable()` ya descarta una disposición con un
  componente que no conoce, y solo la de ese modo. Un test lo fija para `goldset` y
  `candidate`.
- **Los trabajos en marcha salen de la cola,** no del navegador: los que esperan, el que
  está en proceso y su estado. Recargar no los pierde (D12).
- **Un grupo se escribe con vuelta atrás.** Comprobar todas, guardar los bytes de antes,
  escribir, marcar en una sola transacción y pedir un commit con la lista de rutas. Si
  falla la escritura o la marca, se restauran los ficheros. Si lo que falla es el commit,
  se avisa como hoy: el fichero está y el commit no.
- **El historial lo lee `stack-status`,** con la misma lista blanca de rutas que el commit,
  sin seguir renombrados y con un tope de versiones. Devuelve la huella de cada versión,
  que es lo que permite cruzarla con las mediciones (D14).

## Orden y dependencias

```mermaid
flowchart LR
    P["093 en main"] --> A["A · datos"]
    A --> B["B · pantallas"]
    B --> C["C · decidir<br/>en bloque"]
    C --> D["D · historial"]
```

- Los bloques A y B son el primer corte; C, el segundo; D, el tercero.
- La [093](../archivo/093-grabacion-oficial-medible/spec.md) va antes: A usa `official`, y C, su
  comprobación. VC1 y VC4 no dependen de ella y se pueden adelantar.
- La [094](../094-oficial-por-sustituir/spec.md) puede entrar antes o después. Si entra
  antes, VC7 y VC5 recogen sus etiquetas y su formulario relleno.
- En B, primero las piezas (VC5–VC7), luego el menú que las abre (VC8, VC9) y al final se
  retira lo viejo (VC10): hasta entonces la sección de hoy sigue funcionando.

## Checkpoints

- **A.** La API da la página de un caso entera, y con Postgres parado, lo que hay en los
  ficheros.
- **B.** Se llega a un caso con un clic y se decide una provisional sin salir de él. No
  quedan `goldset` ni `candidate`. Comprobado en el escritorio.
- **C.** Siete provisionales entran con un commit; con una rota entre ellas, no entra
  ninguna y se lee cuál.
- **D.** Cada oficial anterior enseña su commit, y su nota si la medición guardó la huella.

## Riesgos

- **El primer corte es grande.** Casi todo es mover componentes. Si la revisión pesa, A va
  en un PR y B en otro.
- **Choca con la 094 en las mismas pantallas.** Quien entre segundo adapta lo suyo; la spec
  dice dónde va cada cosa.
- **La lista de casos se vuelve lenta.** Lee mediciones y provisionales de todos los casos.
  Se consultan juntas, sin traer el contenido de las grabaciones.
- **La ayuda enlaza por página y por panel.** Quitar dos pantallas rompe enlaces: los
  detecta el test de la ayuda, y VC11 va en el mismo PR que VC10.
