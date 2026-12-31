---
title: 5. Probar un cambio
order: 130
kind: guia
summary: Las cuatro pruebas que hay, cuál responde a tu duda y cómo se lanza cada una.
---

Hay cuatro formas de probar un cambio. Empieza siempre por la más barata que responda a tu pregunta.

| Quieres probar… | Prueba | ¿Se paga? | Dónde |
|---|---|---|---|
| Quitar o añadir un revisor, verificar más o menos, publicar más o menos | [Variantes gratis](#variantes-gratis) | No | Consola |
| Una guía o un modelo nuevos en **un** paso | [Examen de un paso](#examen-de-un-paso) | Sí, solo ese paso | Consola |
| Cómo se reparte el código, o si se leen otros ficheros | [El grafo entero con el modelo real](#el-grafo-entero-con-el-modelo-real) | Sí, todo | Escritorio o consola |
| Un cambio en el programa que no toca lo que se pregunta al modelo | [Medir con grabación](#medir-con-grabacion) | No | Escritorio o consola |

Los comandos se ejecutan en una consola, desde la carpeta del repositorio. Ninguno cambia la configuración publicada ni afecta a las reviews de verdad.

## Variantes gratis

Responde a «¿y si quito a este revisor?» o «¿y si publico menos comentarios?». Usa una grabación especial, la **grabación completa**, en la que contestaron todos los revisores posibles y se verificó todo. Con ella se puede simular cualquier combinación sin volver a preguntar.

```
make eval-barrido
```

Para probar un solo caso, `make eval-barrido CASE=m-pedido`.

Tarda menos de un minuto y prueba muchas variantes de una vez. Cada fila cambia **una sola cosa** respecto a los valores de fábrica:

| Nombre de la fila | Qué prueba |
|---|---|
| `fabrica` | Nada: es la fila con la que se comparan las demás |
| `sin:adversarial`, `con:reliability` | El grafo sin ese revisor, o con uno más |
| `verifier_max_findings:5` | Verificar como mucho 5 sitios del código (de fábrica, 20). Los comentarios a cinco líneas o menos, y los que el agrupador cree repetidos, son un solo sitio |
| `umbral:P0` | Exigir verificación solo a los P0 (de fábrica, P0, P1 y P2) |
| `severity_gate:on_unverified=degrade` | Publicar rebajado lo que no se pudo confirmar, en lugar de retenerlo |
| `publish_quota:4` | Un comentario con sitio para 4 bloques (de fábrica, 8) |
| `max_inline:3` | Como mucho 3 comentarios sobre líneas concretas del código |

### Cómo leer una fila

```
caso          variante         merged R/P/T/Rep   policy R/P/T/Rep   publicado R/P/T/Rep   llam   tokens
l-inventario  fabrica          1.00/0.21/4/16     …                  1.00/0.67/1/14        …      …
l-inventario  sin:adversarial  1.00/0.29/4/12     …                  1.00/0.80/1/10        …      …
```

- Los cuatro números separados por barras son **fallos encontrados / precisión / trampas / repetidos**. `1.00` es el 100 %. Los repetidos no bajan la precisión: míralos aparte.
- `merged`, `policy` y `publicado` son los tres momentos: antes de filtrar, tras la política y lo que se publicaría. Para decidir, mira sobre todo **publicado**.
- `llam` y `tokens` son lo que gastaría.

En el ejemplo, sin Adversarial la precisión de `l-inventario` sube del 67 % al 80 % y no se pierde ningún fallo.

Debajo sale otra tabla con la columna `unico`: cuántos fallos encontró **solo** ese revisor. Un revisor con 0 en todos los casos no aporta nada que no encuentren los demás… en estos casos. Lee [la mejora que engaña](saber-si-mejora#la-mejora-que-engana) antes de quitarlo.

## Examen de un paso

Responde a «¿funciona mejor el verificador con estas instrucciones?». Solo ese paso pregunta al modelo; el resto usa la grabación. Así pagas lo mínimo y sabes que, si algo cambia, es por él.

### 1. Escribe tu propuesta en un fichero

En `tests/eval/candidatas/`, con el nombre que quieras y terminado en `.yaml`. Dentro va solo lo que cambia. Por ejemplo, `correccion-sin-estilo.yaml`:

```
guias:
  correctness:
    guide: |
      Aquí va la guía entera del revisor de Corrección, con tu cambio.
```

> [!WARNING]
> Escribe la guía **completa**, no solo la frase nueva: sustituye a la de fábrica. Puedes copiarla de Configuración, sección Nodos. Si alguien la ha cambiado allí, «Restaurar valores» te enseña la de fábrica; no pulses «Publicar» y no habrás cambiado nada.

Para probar otro modelo, el fichero lleva esto, con uno de los que hay en Configuración, sección Registro de modelos:

```
modelos:
  correctness: nombre-del-modelo
```

En el verificador, las claves son `system` e `instructions` en lugar de `guide`.

### 2. Lánzalo

```
make eval-examen NODO=correctness CANDIDATA=correccion-sin-estilo
```

`NODO` es el paso: `correctness` (o el nombre de otro revisor), `verifier`, `orchestrator` o `seams`, el que busca fallos entre partes del código revisadas por separado. Necesita la clave del modelo (`LLM_API_KEY`), en el entorno o en el fichero `.env`.

> [!WARNING]
> Gasta en cuanto lo lanzas: avisa, pero no pide confirmación. Para empezar barato, añade `CASE=m-pedido` y prueba un solo caso.

### 3. Lee el veredicto

El modelo no contesta siempre igual, así que el examen se hace tres veces con lo de fábrica y tres con lo tuyo. Escribe un bloque por caso y, al final, uno que se llama `conjunto`. **Ese último es el que cuenta**:

| Veredicto | Significa | Qué haces |
|---|---|---|
| `mejora` | Mejora más de lo que varía el modelo por azar, y nada empeora | Sigue en el [capítulo 6](saber-si-mejora) |
| `empeora` | Es peor | Descártalo |
| `no concluyente` | La diferencia es tan pequeña que puede ser azar, o unas cosas mejoran y otras empeoran | No has demostrado nada: no lo apliques |
| `muestra insuficiente` | Hay menos de 5 fallos de esa especialidad en los casos | Hacen falta más casos antes de probar |
| `invalida` | No se pudo medir. Dice por qué | Arregla el motivo y repite |

Si examinas un revisor, el bloque trae también `repeated`: cuántas veces repite un fallo que ya había señalado. No entra en el veredicto, así que un cambio puede salir `mejora` y repetirse mucho más. Míralo antes de decidir.

Lo que se compara depende del paso:

| Paso | Qué se mira |
|---|---|
| Un revisor | Sus fallos encontrados y su precisión |
| Verificador | Cuántas trampas tumba (`traps_refuted`, mejor si sube) y cuántos fallos de verdad tumba por error (`true_refuted`, mejor si baja) |
| Orquestador | Si llama a los revisores que hacían falta (`roster_recall`) y a cuántos llama en total (`dispatched`, mejor si baja) |

> [!NOTE]
> Hoy, de los revisores, solo **Corrección** llega a los 5 fallos. Con los demás saldrá siempre `muestra insuficiente`. El verificador y el orquestador no tienen ese límite.

## El grafo entero con el modelo real

Responde a «¿qué pasa si reparto el código de otra forma?». Como cambia lo que lee cada paso, hay que preguntarlo todo otra vez. Es la prueba más cara.

1. Cambia el valor de fábrica en una rama del repositorio.
2. En la consola, desde esa rama: `make eval LIVE=1`. Gasta sin pedir confirmación.
3. Repítelo dos o tres veces antes de sacar conclusiones, porque cada vez sale algo distinto.

También se puede lanzar desde el escritorio: Casos de prueba, **Con el modelo real**. Pero el escritorio mide el código que tiene instalado, no el de tu rama, salvo que [actualices antes el servicio que mide](operativa-normal#6-haz-el-cambio-de-verdad-en-una-rama).

## Medir con grabación

Si el cambio es del programa y no toca lo que se pregunta al modelo, basta con repetir la medición gratis del [capítulo 2](primera-medicion) y compararla con la de antes. En la consola, `make eval` mide el código de tu copia del repositorio.

Si un caso sale «No se pudo medir», es que tu cambio sí modificaba la pregunta: la grabación ha caducado y necesitas una de las pruebas de pago.

> [!WARNING]
> No sirve para probar otro modelo: la nota saldría idéntica, porque usa las respuestas del modelo anterior. Para eso está el [examen de un paso](#examen-de-un-paso).

> [!TECH]
> Las variantes gratis son el *barrido* y se calculan sobre `recorded_completa.json`. Al quitar un revisor, el veredicto del verificador se reutiliza del mismo grupo de comentarios: es una aproximación muy buena, no una medida exacta. El examen compara siempre con los valores de fábrica, no con lo publicado. ADR-0081.
