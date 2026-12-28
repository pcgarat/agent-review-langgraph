Última modificación: 2026-12-28 | Creado: 2026-12-28

# Plan: avisar cuando hay que sustituir una grabación oficial

## Overview

Primero, que las grabaciones nuevas guarden su modelo: cuanto antes entre, menos quedarán
en `desconocido`. Después, la función que da el estado, con su orden de consola y el CI.
Al final, el escritorio y la documentación. Nada llama al modelo. Las tareas están en el
[todo](todo.md); el porqué, en la [spec](spec.md).

## Decisiones de implementación

- **`models` se rellena al guardar.** `_keep_recording()` ya calcula el modelo de cada rol
  con `_models()` para la candidata. Ahí se copian a la grabación los de los roles que
  salen en `order`. Sirve igual para el fichero de la consola y para la candidata, y las
  tres configuraciones pasan por ahí.
- **`Recording.dump()` solo escribe `models` si no está vacío,** como ya hace con `config`.
  Así las de hoy no cambian de bytes.
- **El estado se calcula en dos pasos.** Primero, si se puede medir (OM1). Solo si se
  puede, se comparan los modelos con los de `ModelRegistry.from_settings(Settings(),
  gated=False)`, los de fábrica.
- **Postgres solo se consulta para las que no llevan `models`.** Se miran las candidatas
  de ese caso y ese fichero, y vale la que da los mismos bytes con `dump()`. El almacén
  llega como parámetro; sin él, el estado es `desconocido`.
- **La caché de `web` vive en el proceso.** La clave es la huella del caso y la de los
  bytes de la grabación; el código no cambia sin reiniciar. Guarda si se puede medir, no
  el modelo: así un corte de Postgres no deja `desconocido` fijo. Un cerrojo evita que dos
  peticiones reproduzcan lo mismo a la vez.
- **El CI usa la orden de consola.** `scripts/eval.py oficiales` escribe `::warning` cuando
  corre en GitHub Actions. No hay un segundo camino que mantener.
- **El formulario se rellena dentro de `GoldsetCard`** mientras la 095 no lo mueva: ya tiene los casos marcados, el
  modo y la configuración. Las grabaciones de `grafo` y de `correctness` no se pueden pedir
  en la misma medida: si hay de las dos, sale un botón por configuración.

## Orden y dependencias

```mermaid
flowchart LR
    A["A · la grabación<br/>guarda el modelo"] --> B["B · estado,<br/>consola y CI"]
    P["093<br/>OM1, OM2 y OM4"] --> B
    B --> C["C · escritorio"]
    C --> D["D · documentación<br/>y cierre"]
```

- A no depende de la 093. Conviene que entre antes de la próxima regrabación.
- B necesita OM1; C, además, la comparación de código de OM4.
- La [095](../095-evaluaciones-por-caso/spec.md) rehace Evaluaciones: pasa las grabaciones a
  la página de cada caso y el formulario a un cajón. Si su primer corte entra antes que C,
  las etiquetas y el formulario relleno van allí; si entra después, los mueve la 095. A y B
  no cambian. La etiqueta y el aviso se hacen como componentes sueltos, para poder moverlos.

## Checkpoints

- **A.** Una grabación nueva lleva `models`. Las 20 de hoy se miden igual y `git diff` no
  las toca.
- **B.** Con otro modelo de fábrica, la consola dice `conviene` con los dos nombres y sale
  `0`. Con una guía cambiada dice `sustituir` y sale `2`.
- **C.** El aviso, las etiquetas y el formulario relleno, comprobados en el escritorio.
- **D.** Se cumplen los «Criterios de hecho» de la spec y `make ci` está en verde.

## Riesgos

- **Choque con la 093.** Las dos tocan `eval_jobs.py` y la ayuda de Evaluaciones. A es
  pequeño y se puede mergear antes; B y C esperan a que la 093 esté en `main`.
- **Que un dial publicado mueva el estado en `web`.** Se comparan los de fábrica, y un test
  comprueba que publicar otro modelo no cambia nada.
- **Que hoy no haya ningún `conviene` que enseñar.** Para probar el escritorio se regraba
  `s-reembolso`, el caso más corto, con permiso de una persona, o se usa una grabación de
  prueba con `models` puesto a mano que no se commitea.
