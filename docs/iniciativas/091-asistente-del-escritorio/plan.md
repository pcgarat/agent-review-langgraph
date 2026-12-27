Última modificación: 2026-12-27 | Creado: 2026-12-27

# Plan: un asistente que conoce el proyecto entero

## Overview

El riesgo mayor no es el panel: es que explique mal. Por eso el bloque A construye el
conocimiento y el bucle, y los prueba por consola con el banco de preguntas. Una persona
lee las respuestas antes de seguir. Después vienen los datos vivos (B), el servicio (C) y
el panel (D), que cierran el corte 1 de la [spec](spec.md). La ayuda nueva (E) reutiliza
las explicaciones que hayan funcionado. Las propuestas de diales (F) y de medidas (G) van
al final, y el barrido y el examen desde el escritorio (H) empiezan por su diseño. Las
tareas están en el [todo](todo.md).

## Decisiones de implementación

- **Paquete `agent_review/assistant/`.** `corpus` (qué ficheros entran y cómo se
  trocean), `index` (SQLite FTS5), `tools`, `loop` y `main` (el servicio). El bucle
  recibe sus puertos: un `LlmPort`, el índice y un cliente de datos. La consola, el banco
  y el servicio usan el mismo.
- **El corpus es una lista de lo que entra,** no de lo que se excluye. Un fichero nuevo
  fuera de esas rutas no se indexa. Aun así, un test busca `secrets/`, `data/`, `var/` y
  `.env` en el índice.
- **Trozos con sentido.** Markdown, por apartado y con sus títulos superiores. Python, por
  función y clase, con `ast`. TypeScript, por rangos de líneas. Cada trozo lleva ruta,
  líneas, clase de fuente, estado (el de un ADR o una spec) y fecha. Con eso el modelo
  distingue presente de historia (D5) y el escritorio enlaza.
- **El índice se construye en una etapa propia del `Dockerfile`.** `.dockerignore` deja de
  excluir `docs`, pero solo esa etapa lo copia: las demás imágenes no lo llevan. El
  índice guarda `code_digest`, y el panel avisa si no coincide con el de `web`.
- **El mapa del sistema es un YAML,** `assistant/mapa.yaml`: piezas, qué hace cada una en
  una frase y dónde se explica. Un test comprueba que cada ruta existe.
- **Un turno es una petición de herramientas o la respuesta.** Las herramientas se piden
  con un objeto JSON, como en `tool_loop`; la respuesta es markdown, sin envolverla en
  JSON. No se usa la llamada a herramientas nativa del proveedor: `LlmPort` no la tiene.
- **El servicio no lee Postgres, así que `web` le manda los diales** en cada pregunta: el
  modelo, su proveedor y los topes. Es lo que ya hace el worker con el `fix-worker`. La
  clave viaja como referencia `${LLM_API_KEY}`, que resuelve el servicio.
- **La sesión del asistente es una fila más de `panel_sessions`** con un `role` que rebaja
  el de la cuenta y una caducidad de minutos. Una migración añade la columna, vacía en las
  sesiones normales. El rol efectivo es el menor de los dos. Se revoca al terminar la
  pregunta.
- **`web` guarda la conversación y cuenta el gasto.** Los dos viven en Redis, por usuario.
  El servicio devuelve los tokens de cada pregunta y no guarda estado.
- **El banco vive en `tests/asistente/preguntas.yaml`.** Cada pregunta lleva qué debe
  afirmar, qué fuentes valen y qué no puede decir. Se comprueba solo lo comprobable (la
  fuente citada existe y es de las que valen, las cifras coinciden con las de la
  herramienta). Si se entiende lo puntúa una persona. Correr el banco gasta: avisa antes
  del número de preguntas y no entra en `make ci`.
- **Lo que se prueba en `make ci` no llama al modelo.** El bucle se prueba con un doble de
  `LlmPort`.

## Orden y dependencias

```mermaid
flowchart LR
    A["A · sabe y explica<br/>(por consola)"] --> V{"visto bueno<br/>de una persona"}
    V --> B["B · datos vivos"]
    B --> C["C · servicio"]
    C --> D["D · panel"]
    D --> E["E · ayuda nueva"]
    D --> F["F · propone diales"]
    D --> G["G · propone medidas"]
    G --> H["H · barrido y examen<br/>(diseño aparte)"]
```

- Dentro de A, el índice (AS1–AS3) y el banco (AS6) van en paralelo.
- AS9 y AS10 no dependen del bloque A y pueden adelantarse.
- E, F y G son independientes entre sí.
- La [088](../archivo/088-evaluador-que-afina-el-grafo/spec.md) no bloquea nada. Mientras no estén
  los casos apartados (AF32), el asistente tiene que decir que faltan.

## Checkpoints

- **A.** Por consola responde al banco, y una persona da por buenas las explicaciones. Si
  no llega al nivel de la respuesta de referencia, se prueba otro modelo o se corrige la
  búsqueda antes de construir nada más.
- **B.** Responde sobre una medición y una review reales, y su sesión recibe `403` en
  todas las rutas de comando.
- **C.** `make up` levanta el servicio, y una pregunta por la API devuelve pasos y
  respuesta.
- **D.** Corte 1 terminado: alguien que no conoce el proyecto lo usa y sabría qué hacer
  después.
- **E.** Una persona lee la ayuda nueva y la aprueba.
- **F y G.** Una tarjeta rellena el borrador o el formulario, y nada cambia hasta que la
  persona confirma.
- **H.** Diseño escrito en la spec y aprobado.

## Riesgos

- **El modelo actual no explica bien.** Es la primera cosa que se mide, en AS8, con el
  mismo banco para cada modelo que se pruebe.
- **La búsqueda por texto no encuentra lo que se pregunta con otras palabras.** El banco
  incluye preguntas con vocabulario de fuera del proyecto. Si fallan por eso, entra la
  búsqueda semántica.
- **Las specs archivadas tapan a los documentos vivos** porque son muchas más. El orden de
  resultados pesa la clase de fuente, y el banco trae decisiones sustituidas.
- **Una respuesta larga tarda.** El panel enseña los pasos desde el primer segundo. El
  banco anota tiempo y tokens, y con ese dato se fijan los topes.
- **La página de ayuda y el asistente se contradicen.** La ayuda nueva entra en el corpus
  con la autoridad de un documento vivo, y la regla de mantenimiento obliga a corregir los
  dos a la vez.
