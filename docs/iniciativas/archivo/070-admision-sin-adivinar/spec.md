Última modificación: 2026-12-12 | Creado: 2026-12-12

# La admisión no adivina al llamador

> **Estado:** implementada (2026-12-12)

## Objetivo

Que un hallazgo salga solo cuando el resultado incorrecto ya está en las líneas
que el revisor recibió. Lo que solo es verdad si un código no leído se comporta
de una manera concreta se queda en `residual_risks` y no se emite.

En el comentario del [PR 107](https://github.com/pcgarat/agent-review-langgraph/pull/107)
eso se incumplió. Varios P2 describen un fallo que aparece «si el padre
reconstruye el objeto en cada render» o «si el job se reentrega», sin haber
leído ese padre ni ese job. La cola de
[ADR-0070](../../../adr/0070-el-defecto-anclado-es-hallazgo.md) les dice que un
llamador aún no leído no degrada un defecto ya anclado. En un diff pequeño del
gold set esa frase salva bugs reales. En un PR grande convierte cada
condicional en hallazgo.

El tamaño de ese problema se midió el 2026-12-12, contrastando los 65
hallazgos con el commit revisado (`196f918`): 6 reales, todos P3. Los
condicionales sobre un llamador son unos 7. Hay 28 falsos que leen mal código
que el PR sí traía, casi siempre en otro lote, y 19 que no son defectos. Esta
spec ataca la parte que depende del texto que recibe el modelo. El filtro que
lee es la [073](../../073-verificador-que-lee/spec.md), y el reparto en lotes es
la deuda D37 de [arquitectura §7](../../../arquitectura.md).

La etiqueta «fuera del diff» tiene que significar que la línea citada no está
en el diff del PR. Hoy el modelo la pone cuando el fichero no estaba en su
lote, y el resumen la pinta tal cual (`_finding_labels`).

La intención que leen las personas tiene que salir del título y del cuerpo del
PR, no de un diff recortado. En el 107 el bloque Intención inventó que la barra
«permite reordenar canales», y dos hallazgos revisaron contra esa frase. Las
personas tampoco reciben el cuerpo: `_pr_metadata` solo pasa repo, número y
URL. El del 107 dice que Eliminar y Relanzar quedan «activos si está parada
(terminada, en pausa o descarte)», y cuatro hallazgos tratan esa decisión como
defecto.

## No-objetivos

- Reescribir [ADR-0070](../../../adr/0070-el-defecto-anclado-es-hallazgo.md). Al
  aprobarse, un ADR nuevo lo extiende. El defecto cuyas líneas ya muestran el
  resultado incorrecto sigue siendo hallazgo.
- Promover o interpretar la prosa de `residual_risks`. No hay array nuevo.
- Editar la guía de la skill (`image/claude/skills/**`). La cola manda, como
  en la 068.
- Tirar los hallazgos de confianza 50. El cupo y el informe son
  [071](../../071-comentario-con-cupo/spec.md) y
  [072](../../072-informe-del-hallazgo/spec.md).
- Cambiar el matcher del gold set ni mover un ancla.
- Cambiar la skill del motor `claude`. El nodo `intent` es del grafo `llm`.

## Decisiones

1. La cola y el parche de presupuesto distinguen dos casos. Si las líneas del
   mensaje ya muestran el resultado incorrecto, se emite el hallazgo y el
   alcance no leído (quién persiste, quién llama) va en `residual_risks`, al
   lado, como hoy. Si el resultado solo aparece al suponer cómo se comporta un
   código que el mensaje no trae, no hay hallazgo: esa suposición es la nota.
   Se retira la frase que prohíbe dejar el defecto en la nota «porque el
   llamador sigue sin leer».
2. No hay un parser de la prosa. Un «si el llamador…» mal escrito no se
   detecta con una expresión regular. La segunda red es el verificador de la
   [073](../../073-verificador-que-lee/spec.md), que lee el código del que
   depende la premisa. (Corregido el 2026-12-12: el borrador encargaba esa red
   al informe de la 072, que no lee.)
3. `context_scope` lo calcula el merge, una sola vez, con las líneas añadidas
   del diff de la review (el mismo unificado que usa `publish` para el ancla).
   `outside_diff` si la línea no está entre esas añadidas. El valor que mande
   el modelo no pinta la etiqueta. El revisor de tooling ya hace esa cuenta
   por su lado; el merge la unifica y la suya no cambia de resultado.
   (Corregido el 2026-12-12, al aprobar: tooling recoloca su línea en la
   añadida más cercana y marca `outside_diff` cuando la que señaló la
   herramienta no estaba añadida, 007 Q3. Recalcular con la línea recolocada le
   cambiaría el resultado. El merge recalcula solo los hallazgos de personas
   no `grounded`; los `grounded` conservan su cálculo.)
4. Un hueco de test, un helper duplicado o un coste sin un resultado
   incorrecto que alguien pueda observar van a `testing_gaps` o a
   `residual_risks`. No son un P2. Hace falta el resultado observable.
5. `scope` ya llama a `VcsPort.get_pull_request` (`_launch_facts`) y guarda
   la URL y la rama. Guarda también `title` y `description` en el estado. No
   hay una llamada nueva al VCS. `intent_node` los mete en su llamada, y las
   personas los reciben en `pr-context`, al lado de repo, número y URL. Si
   `description` viene vacía, los dos prompts llevan la frase «Este PR no trae
   cuerpo.» y no se le pide al modelo inventar una promesa. El cuerpo va en el
   prompt de las personas, así que cambia la huella, como la decisión 1: la
   misma regrabación sirve para las dos.
6. Cambiar la cola cambia la huella del replay
   ([ADR-0017](../../../adr/0017-replay-determinista-con-fingerprint.md)).
   `make eval` aborta hasta `make eval RECORD=1`. La grabación nueva tiene
   que seguir publicando `token-en-bitacora` y el defecto de la transferencia.
   Si uno de los dos vuelve a la nota, la cola está mal y no se da por hecha.
7. El caso de precisión con la forma del 107 entra en esta spec (decidido el
   2026-12-12, al aprobar). Se escribe y se graba **antes** de tocar la cola,
   con el texto de hoy: esa grabación es la referencia contra la que se mide
   la decisión 1. La [073](../../073-verificador-que-lee/spec.md) también se mide
   con él.
8. El trabajo se parte en tres bloques (decidido el 2026-12-12, al aprobar):
   primero la etiqueta (decisión 3), que no cambia la huella; después el caso
   de precisión con su grabación de referencia; al final el cuerpo del PR, la
   cola y la decisión 4, que comparten una sola regrabación.

## Diseño o contrato

La regla vive en `_cola` y en `_budget` (`src/agent_review/prompt_assembly.py`),
con y sin herramientas. El texto viejo del llamador no leído no queda en
ninguna de las dos ramas.

`LlmReviewer._context_scope` deja de copiar el enumerado del modelo al
hallazgo que se publica. El merge, al agrupar, llama a una función pura:
línea citada en las añadidas del diff de la review → `in_diff`; si no →
`outside_diff`. Un fichero de otro lote sigue `in_diff` si su línea está en
el diff del PR. La etiqueta del resumen no cambia de sitio: sigue siendo
`_finding_labels`, leyendo ya el valor calculado.

`scope` deja `pr_title` y `pr_description` en el estado, sacados del
`PullRequestInfo` que ya pide. `intent_node` (`graph/build.py`) arma su prompt
con ellos. El diff recortado (`_DIFF_CAP`) se queda: el cuerpo del PR no
sustituye al diff, van los dos. `_pr_metadata` (`prompt_assembly.py`) añade
título y descripción a lo que ya pasa. Un estado anterior a este cambio, sin
esas claves, se trata como un PR sin cuerpo.

## Riesgos

- La frase nueva puede devolver al modelo al aprieto de la 068 y aparcar un
  defecto que sí estaba en el mensaje. Por eso el criterio de la regrabación
  nombra los dos defectos. Si fallan, no se abre un parser: se corrige la
  frase.
- El diff de la review y el del lote no son el mismo. Calcular la etiqueta
  con el lote volvería a marcar «fuera del diff» un fichero que el PR sí toca.
- `get_pull_request` en un caso del gold set puede traer descripción vacía.
  La frase fija evita que la intención invente un requisito; no inventa un
  cuerpo.
- Otra regrabación del gold set es el coste de tocar la cola. No se reutilizan
  los `recorded.json` del 2026-12-12.
- La cola puede no mover la precisión. El gold set mide el recall en cinco
  casos pequeños con una sola persona. El fallo del 107 es un diff grande,
  partido en lotes y con once personas. Sin un caso de esa forma, la
  regrabación solo dice que no se perdieron los dos defectos de la 068.
- El cuerpo del PR puede mentir o quedarse corto. Un PR que describe mal su
  cambio guía mal a las personas. Es el mismo riesgo que con el diff: lo que
  lee el revisor es lo que el autor escribió.

## Criterios de hecho

- El sistema ensamblado, con y sin herramientas, lleva las dos ramas (el
  resultado ya visible se emite; el que depende de código ausente no) y no
  lleva la frase del llamador aún no leído.
- Un hallazgo cuya línea está en el diff del PR se etiqueta `in_diff` aunque
  el modelo haya dicho `outside_diff`. Uno cuya línea no está en las añadidas
  se etiqueta `outside_diff` aunque el modelo haya dicho `in_diff`.
- La llamada de `intent` y el `pr-context` de las personas llevan el título y
  la descripción cuando el puerto los trae. Con la descripción vacía, los dos
  llevan «Este PR no trae cuerpo.» `scope` es el único nodo que llama a
  `get_pull_request` para esto.
- Un replay anterior a este texto aborta por huella. Tras `make eval RECORD=1`,
  `token-en-bitacora` entra en hallazgos y el defecto de la transferencia se
  publica anclado, como en la 068.
- El sistema ensamblado lleva la regla de la decisión 4: un hueco de test, un
  helper duplicado o un coste sin resultado observable van a `testing_gaps` o
  a `residual_risks`. Esto se comprueba en el ensamblado, no en la respuesta.
  Por la decisión 2 no hay código que filtre la respuesta, así que un test
  que exija que el modelo no emita ese `Finding` solo probaría el doble.
- El gold set tiene un caso con la forma del 107 (varios lotes, el llamador y
  el llamado en lotes distintos, un cuerpo de PR que declara una decisión de
  diseño, trampas que solo caen leyendo al llamador) y una grabación de
  referencia hecha con la cola de antes. Tras la regrabación, el informe
  compara los dos: perder un defecto real que la referencia publicaba impide
  dar la cola por hecha; que las trampas no bajen se anota en la spec, como
  dice el riesgo, y no la bloquea.

  *Medido el 2026-12-12.* El caso es `l-despensa`. Referencia: recall 1.0,
  8 publicados, precisión 0.375, 2 de 3 trampas. Cola nueva: recall 1.0,
  6 publicados, precisión 0.50, las mismas 2 trampas. No se pierde ningún
  defecto real. Las trampas no bajan: `despensa-sin-validar` cae en los dos
  textos porque la despensa viaja en el lote del contrato y el modelo no lo
  lee. Se anota aquí y no se abre un parser, como dice el riesgo. `rango-sin-guardia`
  tampoco baja: el modelo publica el caso vacío en los dos textos.

## Preguntas abiertas

Ninguna. Las dos que había (el caso de precisión y partir el trabajo) se
cerraron al aprobar, el 2026-12-12: son las decisiones 7 y 8.

El cupo del comentario y el texto que se lee en el PR están en la 071 y la
072. El verificador está en la 073.
