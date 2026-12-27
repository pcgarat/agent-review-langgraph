---
title: 8. Crear un caso
order: 155
kind: guia
summary: De dónde sale un buen caso, qué ficheros lleva, cómo se graba y qué es un caso apartado.
---

Un examen solo dice algo de lo que pregunta. Si ningún caso tiene fallos de rendimiento, no hay forma de saber si el revisor de rendimiento es bueno. Entonces toca crear un caso.

Se hace en el repositorio y hay que saber leer código. Si no es tu caso, puedes aportar lo más valioso, que es la idea: qué se le escapó a la review, o de qué se quejó sin razón.

## Cuándo merece la pena

- **Un revisor tiene pocos datos.** Con menos de 5 fallos de su especialidad, sus porcentajes no dicen nada.
- **La review falló en un cambio de verdad** y ningún caso recoge ese tipo de error.
- **Se queja siempre de lo mismo** sin razón: es una trampa que falta.

## De dónde sacar la idea

De las reviews de verdad. Si para el mismo cambio tienes una review hecha con los revisores del grafo y otra con Claude, este comando las compara y no cuesta nada:

```
make eval-maestro REPO=empresa/proyecto PR=42
```

Da una lista de **pistas**: lo que Claude vio y el grafo no, y lo que el grafo publicó y Claude no. Una pista no es una respuesta correcta: una persona tiene que decidir si es un fallo de verdad.

> [!WARNING]
> No copies código de un cliente en un caso. Inventa uno pequeño que tenga **el mismo tipo de error**.

## Qué lleva un caso

Una carpeta en `tests/eval/gold/`. Lo más fácil es copiar la estructura de uno parecido, sin sus grabaciones:

| Fichero | Qué es |
|---|---|
| `fixtures/base/` | Los ficheros **antes** del cambio |
| `fixtures/head/` | Los ficheros **después** del cambio, con los fallos y las trampas dentro |
| `diff.patch` | La diferencia entre los dos. Se genera, no se escribe |
| `labels.yaml` | Las respuestas: qué es un fallo y qué es una trampa |

Hay tres tamaños, y el caso tiene que encajar en uno:

| Tamaño | Ficheros que cambian | Líneas que cambian |
|---|---|---|
| S | 1 | Menos de 40 |
| M | De 4 a 6 | De 60 a 120 |
| L | 12 o más | 250 o más |

## Paso a paso

### 1. Escribe el código y genera la diferencia

Con las dos carpetas de `fixtures` listas, desde `tests/eval` y con el nombre de tu caso:

```
uv run --extra dev python -c "import goldset, pathlib; d = pathlib.Path('gold/m-nuevo'); (d / 'diff.patch').write_text(goldset.render_diff(d / 'fixtures/base', d / 'fixtures/head'))"
```

### 2. Escribe las respuestas

En `labels.yaml`. Los fallos van en `expected` y las trampas en `must_not_report`. Cada una lleva:

| Campo | Qué pones |
|---|---|
| `id` | Un nombre corto: es el que verás en «Qué falló y por qué» |
| `file`, `line`, `anchor` | El fichero, la línea en `head` y el texto exacto de esa línea |
| `subset` | De qué revisor es: `correctness`, `security`, `performance`… |
| `difficulty` | Qué hay que leer para verlo: desde `obvio`, si está en la línea que cambia, hasta `ajeno`, si está en un fichero que el cambio no toca |
| `evidence`, `evidence_file` | Si no se ve en la línea que cambia: el texto que lo demuestra y en qué fichero está |
| `severity` | De P0 a P3. Solo en los fallos |
| `why` | Por qué es un fallo, o por qué parece uno y no lo es |
| `match` | Una o varias palabras que tendría cualquier comentario que hable de esto |

Dos consejos:

- **Pon siempre trampas**, no solo fallos. Si no, premias al que se queja de todo.
- **Escribe las respuestas mirando el código, no lo que contesta la review.** Si las ajustas a lo que dijo, el examen siempre sale bien.

### 3. Comprueba que está bien hecho

Desde la carpeta del repositorio:

```
uv run --extra dev pytest tests/eval/test_eval_goldset.py
```

Revisa que el tamaño encaje, que cada línea exista y que las respuestas estén separadas. Un caso nuevo hace fallar además dos comprobaciones, `test_la_grabacion_es_la_de_la_hoja_y_no_hay_baseline` y `test_el_replay_de_la_regrabacion_mide`. La primera se arregla al grabar. La segunda lleva la cuenta de los casos grabados: súbela en uno.

### 4. Grábalo

Un caso nuevo necesita tres grabaciones. Todas se pagan, y los comandos no piden confirmación:

| Para | Comando |
|---|---|
| Medir el grafo entero | `uv run --extra dev python scripts/eval.py record --case tests/eval/gold/m-nuevo` |
| Medir un solo revisor | El mismo, con `--config correctness` al final |
| El barrido y el examen | `make eval-completa CASE=m-nuevo`, y después [hazla oficial](aplicar-el-cambio#hacerla-oficial) |

Las dos primeras se pueden hacer también en el escritorio con **Grabar de nuevo**: quedan como provisionales y hay que hacerlas oficiales.

### 5. Repasa lo que contestó y haz el commit

Lee los comentarios que no coinciden con ninguna respuesta. A veces la review tiene razón y es a ti a quien se le escapó un fallo: apúntalo en `labels.yaml`. Cambiar solo las respuestas no caduca la grabación.

Después haz el commit del caso con sus grabaciones y **mide otra vez**: con un caso más, el total cambia, y las mediciones de antes ya no sirven como punto de partida.

## Casos apartados

Son casos que **no ve quien afina el grafo**. Sirven para descubrir si las mejoras son reales o si solo te has aprendido los casos de siempre: mira [aprenderse el examen](saber-si-mejora#4-aprenderse-el-examen).

Se hacen igual, con tres diferencias:

- **Los escribe otra persona**, no quien ajusta las guías.
- **Nunca entran en el repositorio**, ni un momento: su historial los conservaría. Se preparan y se graban en una carpeta de fuera. Tampoco vale apartar uno de los casos de siempre.
- **Se guardan en la base de datos**, con el sistema en marcha:

```
make eval-apartar CASO=/ruta/fuera/del/repositorio/x-nuevo
```

Para corregir uno, carga otra vez la carpeta con el mismo nombre: queda como una versión nueva. Guarda tú esa carpeta, porque sus grabaciones también caducan y habrá que renovarlas y volver a cargarlo.

> [!TECH]
> El detalle de los campos y de las dificultades está en `docs/desarrollo.md`, «Evaluación de la review». Los casos son sintéticos por decisión: ADR-0066.
