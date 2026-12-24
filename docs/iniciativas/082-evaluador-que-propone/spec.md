Última modificación: 2026-12-24 | Creado: 2026-12-23

# El evaluador propone mejoras y las mide

> **Estado:** borrador

## Objetivo

Que un modelo lea cómo salió una medición o una review y proponga qué cambiar, y
que el banco mida cada propuesta medible contra la fábrica antes de que una
persona decida. Hay dos entradas:

- **Una corrida del gold set.** El analista sabe por qué falló cada etiqueta.
- **Una ejecución real, bajo demanda.** Una persona elige una review de un PR
  real y pide el análisis. No hay etiquetas: el analista juzga por su cuenta.

Hoy la corrida ([ADR-0071](../../adr/0071-corridas-del-gold-set.md)) ya guarda
todo lo necesario para diagnosticar: la foto (código, guía, configuración, forma
del grafo y diales), el informe del matcher por caso y una causa por etiqueta
(`acierto`, `trampa`, `invisible`, `lote`, `puerta`, `roster`, `ancla`,
`revisor`; `eval_runs._cause`). Lo que falta es quien lea eso y diga qué tocar.
Ahora lo hace una persona a mano, mirando la corrida y la ficha.

En una ejecución real no hay oráculo, pero el hilo y su recorrido (la 075)
guardan el diff, los hallazgos de cada persona, los descartes con su motivo, el
`merged`, las decisiones de la política y del verificador y lo que se publicó.
Es lo que hoy lee una persona cuando mide una review a mano, como se hizo con
los 65 hallazgos del PR 107.

Todo se hace sin LangSmith: las corridas, el matcher, `compare()` y el banco ya
están en el repo, y las propuestas se guardan en la misma base de datos.

## No-objetivos

- Publicar nada solo. El analista no cambia diales, guías, código ni casos.
  Aplicar una propuesta es un acto humano, por el panel o con un commit.
- Un nodo del grafo de review. El analista corre fuera del grafo, por el mismo
  motivo por el que el matcher no es un nodo (ADR-0071): no puede contaminar el
  prompt que se mide.
- Analizar cada review real automáticamente. Sobre una ejecución, el análisis
  se lanza solo bajo demanda.
- Copiar código de un PR real al gold set. El gold set es sintético
  ([ADR-0066](../../adr/0066-gold-set-sintetico.md)): un caso que nace de una
  review real reproduce el patrón con código escrito para la medida.
- Un bucle que itere solo hasta mejorar. Una pasada propone y mide; si hace
  falta otra, la lanza una persona.
- Medir propuestas de código. El analista las redacta; medirlas exige
  implementarlas.
- Escribir en `tests/eval/gold/`. Un caso propuesto es un borrador que una
  persona revisa y añade.
- LangSmith o cualquier otro servicio de evaluación externo.

## Decisiones

- **D1 (2026-12-23).** El analista propone sobre cuatro cosas: la guía de un
  rol, la configuración de evaluación (diales), el código del grafo y los casos
  del gold set.
- **D2 (2026-12-23).** Propone y se mide solo. Cada propuesta medible se
  convierte en una configuración candidata, el banco la corre contra el modelo
  real y `compare()` da `mejora`, `empeora` o `no concluyente` frente a la
  fábrica. Una persona decide si la aplica.
- **D3 (2026-12-23).** El modelo del analista es un dial nuevo del motor `llm`
  (`llm_model_analista`), registrado como los demás roles. Como pasa con el
  verificador ([ADR-0042](../../adr/0042-motor-y-modelo-por-review.md)), no
  puede ser el modelo del rol que se mide: no se juzga a sí mismo.
- **D4 (2026-12-23).** Además de una corrida del gold set, se puede analizar
  bajo demanda una ejecución real que no pertenece al gold set. Las propuestas
  medibles que salen de ella se miden igual, en el banco sobre el gold set.
- **D5 (2026-12-23).** Todo lo que el evaluador hace por consola se puede hacer
  también desde el escritorio: lanzar el análisis sobre una corrida o sobre una
  review, ver las sospechas y las propuestas, lanzar su medida y abrir las
  corridas que la midieron. Se apoya en el mecanismo de la
  [083](../archivo/083-gold-set-desde-el-escritorio/spec.md) (trabajos de evaluación en
  el worker y las pantallas del gold set), así que la 082 va después de la 083.

## Diseño o contrato

### Entrada A: una corrida del gold set

Una corrida cerrada cuya conclusión no sea `invalida`, identificada por su `id`
de `eval_runs`. Por cada caso, el analista recibe:

- las causas por etiqueta,
- los hallazgos publicados que no casaron y las trampas publicadas,
- la foto de la corrida (diales, hash y texto de la guía, `graph_shape`),
- el texto de la guía de cada rol de la foto.

### Entrada B: una ejecución real, bajo demanda

Una ejecución terminada del motor `llm`, identificada por su `review_key`, cuyo
hilo siga en el checkpointer (los completados antiguos se podan). Una ejecución
pausada no se analiza hasta que termine. El analista recibe:

- el diff que vieron las personas (después de `scope`) y lo que `scope` dejó
  fuera, con su motivo,
- los hallazgos de cada persona, los descartes por filtro y el `merged`,
- las decisiones de la política y del verificador, y lo que se publicó,
- el recorrido de la 075 (nodos, ventanas, gasto, lotes fallidos),
- la foto de diales y modelos del hilo (`dial_snapshot`) y el texto de la guía
  de cada rol.

Sin etiquetas, cada juicio del analista es una **sospecha**: «este hallazgo
publicado parece falso», «este defecto del diff no salió», «el verificador
descartó algo cierto». Cada sospecha cita el hallazgo (persona, fichero y línea)
o el hunk del diff en el que se apoya. Una sospecha sin cita, o con una cita que
no está en el hilo, se descarta.

Se lanza con `make eval-analiza REVIEW=<review_key>` o desde la ficha de la
review (D5).

### Salida: propuestas tipadas

El analista devuelve JSON con un contrato validado (como el de los revisores:
lo que no lo cumple se descarta con su motivo). Hay cuatro tipos:

| Tipo | Contenido | ¿Se mide? |
|---|---|---|
| `guia` | rol y texto nuevo de la guía | sí, en el banco |
| `config` | campos de `EvalConfig` que cambian | sí, en el banco |
| `codigo` | nodo o fichero, diagnóstico y cambio sugerido en prosa | no |
| `caso` | borrador de `labels.yaml` (caso nuevo o etiqueta nueva) | no |

Todas las propuestas tienen que citar lo que las motiva: etiquetas y causas en
la entrada A, sospechas en la entrada B. Si una propuesta no cita nada, o cita
algo que no existe en la corrida o en el hilo, se descarta (es el mismo criterio
que aplica L0 a una cita que no se ancla al diff).

Una propuesta `caso` que nace de una ejecución real describe el patrón del
defecto (o de la trampa) y propone un caso sintético con su etiqueta y su
`difficulty`. No lleva código del PR real.

### Medida

Cada propuesta `guia` o `config` se convierte en una configuración de
evaluación candidata con su propio nombre y su propio hash de guía. El banco la
corre en vivo sobre los casos del gold set con el motor `llm` (nunca con
`claude`, como en la skill `goldset`), y la corrida queda guardada como
cualquier corrida `banco`, con su veredicto frente a la fábrica. Las compuertas
de la guardia siguen mandando: un P0 que deja de salir o una trampa publicada
cuentan como fallo aunque el recall suba.

En la entrada B, el gold set puede no contener el fallo que vio el analista. Por
eso, para una propuesta que nace de una ejecución real, el banco funciona como
guardia: comprueba que no empeora y que no salta ninguna compuerta. Que arregle
lo que se vio en el PR real queda como sospecha, salvo que la pregunta 7 decida
volver a correr ese PR con la candidata.

Para esto, el banco tiene que aceptar dos cosas que hoy rechaza
(`banco.measure_cell`):

- una guía que no es la del documento, cuando viene de una candidata con su hash;
- un roster distinto de `correctness`, si las guías de otros roles entran en el
  alcance (ver pregunta 5).

### Salvaguarda contra el sobreajuste

Antes de medir una guía candidata, una comprobación determinista la rechaza si
contiene fragmentos `match` de las etiquetas o rutas de los ficheros de los
casos. Una guía que dice «busca el reembolso duplicado en `pedido.py`» no mejora
la review: se aprende el examen.

### Dónde queda

Cada análisis se guarda en Postgres (con una migración nueva) junto a su
origen: una corrida (`eval_runs`) o una ejecución (`review_key`), nunca las dos.
Enlaza con las corridas que midieron sus propuestas. No depende del hilo después
de guardarse: copia las citas que usa, porque el hilo puede podarse. Se lanza
con `make eval-analiza RUN=<id>` o `make eval-analiza REVIEW=<review_key>`, y
desde el escritorio (D5).

### En el escritorio

- **En la corrida** (`EvalCard`): «Analizar» lanza el análisis de esa corrida.
- **En la ficha de una review** terminada del motor `llm`: «Analizar» lanza el
  análisis de esa ejecución. Si el hilo está podado o la review no ha terminado,
  el botón dice por qué no se puede.
- **Análisis:** las sospechas y las propuestas con sus citas, que llevan al
  hallazgo, a la etiqueta o al hunk citado. Cada propuesta medible enseña su
  veredicto y abre la corrida que la midió. Una propuesta descartada enseña su
  motivo.
- **Aplicar sigue siendo humano.** Una propuesta `guia` abre el editor de la
  guía de ese rol con el texto propuesto, sin guardarlo. Una `config` enseña los
  diales que cambiaría. Una `codigo` o una `caso` se copian como texto.

Como en la consola, una medida en vivo avisa del gasto antes de lanzarse.

## Riesgos

- **Sobreajuste.** Con siete casos, una guía puede mejorar el gold set y
  empeorar las reviews reales. La salvaguarda de arriba solo atrapa el caso
  burdo.
- **Ruido del modelo.** La candidata se mide en vivo y la fábrica, con su
  grabación. Una `mejora` puede deberse a la variación entre llamadas y no a la
  propuesta.
- **Gasto.** Medir una candidata cuesta una pasada en vivo por cada caso, más
  la llamada del analista. Sin un tope, un análisis con cinco propuestas son
  más de 35 llamadas.
- **Un juez sin oráculo.** En una ejecución real, que el analista diga que un
  hallazgo es falso no lo hace falso. Sus sospechas se presentan como tales, y
  solo el banco mide una propuesta.
- **El código del cliente sale a otro modelo.** El analista lee el diff de un
  repositorio real. Si `llm_model_analista` es de otro proveedor que los
  revisores, ese código llega a un sitio donde antes no llegaba.
- **El hilo ya no está.** Una ejecución antigua puede estar podada y no se
  puede analizar.
- **Propuestas de código sin contraste.** Un diagnóstico de código puede sonar
  convincente y ser falso. Por eso va como texto con citas y no se mide.

## Criterios de hecho

- `make eval-analiza RUN=<id>` sobre una corrida con fallos devuelve propuestas
  de los cuatro tipos que el contrato permite, cada una con citas válidas.
- `make eval-analiza REVIEW=<review_key>` sobre una ejecución real terminada
  devuelve sospechas citadas y propuestas. Una cita que no está en el hilo se
  descarta, con su motivo.
- Sobre una ejecución podada, en curso o del motor `claude`, el análisis no
  arranca y dice por qué.
- Una propuesta `caso` que nace de una ejecución real no contiene líneas del
  diff del PR.
- Un análisis guardado se puede reabrir después de que se pode su hilo.
- Todo lo anterior se puede hacer también desde el escritorio: lanzar el
  análisis desde una corrida y desde la ficha de una review, ver sus sospechas y
  propuestas y abrir las corridas que las midieron.
- Cada propuesta `guia` o `config` tiene su corrida `banco` enlazada y un
  veredicto de `compare()`.
- Una guía candidata con un fragmento `match` de una etiqueta se rechaza sin
  medirse, con su motivo.
- Ningún dial, guía, código o caso cambia sin una acción humana.
- El analista no puede usar el mismo modelo que el rol que se mide: el registro
  lo rechaza.
- Un análisis no supera el tope de gasto configurado.

## Preguntas abiertas

1. Resuelta el 2026-12-23: también desde el escritorio (D5).
2. ¿Se aparta un subconjunto de casos que el analista no ve, para medir con
   ellos si la mejora generaliza? Con siete casos quedarían cinco para ver y dos
   para medir.
3. ¿Se mide también la fábrica en vivo en la misma pasada, para comparar en vivo
   contra en vivo y no contra una grabación? Reduce el ruido y duplica el gasto.
4. ¿Cuál es el tope de gasto de un análisis: número de propuestas medibles,
   llamadas o tokens?
5. El banco solo mide `correctness`. ¿Se amplía a `security`, `arch` y
   `verifier` para medir sus guías, o las propuestas sobre esos roles quedan
   como texto sin medir?
6. ¿Las grabaciones de las candidatas se guardan, para poder repetirlas sin red,
   o se descartan después de medir?
7. En la entrada B, ¿se vuelve a correr el mismo PR con la candidata (sin
   publicar) para que el analista compare las dos reviews? Necesita acceso al
   VCS y otra pasada en vivo, y la comparación sigue siendo de un modelo, sin
   oráculo.
8. ¿Se analizan también las ejecuciones del motor `claude`? Sus hallazgos
   vienen de la skill y no del grafo de personas, así que las propuestas de guía
   y de diales no le aplican.
9. ¿El modelo del analista tiene que ser del mismo proveedor que los revisores
   cuando analiza una ejecución real, para que el código del cliente no salga a
   otro sitio?
