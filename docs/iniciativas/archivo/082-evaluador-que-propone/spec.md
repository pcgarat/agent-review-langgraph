Última modificación: 2026-12-24 | Creado: 2026-12-23

# El evaluador propone mejoras y las mide

> **Estado:** sustituida por 088

El 2026-12-24 la [088](../../088-evaluador-que-afina-el-grafo/spec.md) (el
evaluador afina el grafo entero) la sustituyó, sin que llegara a código: el
analista pasa a ser Claude Code y la medida cubre todos los nodos.

## Objetivo

Que un modelo lea cómo salió una medición o una review y proponga qué cambiar, y
que el banco mida cada propuesta medible contra la fábrica antes de que una
persona decida. El analista lee el grafo `llm` entero y puede proponer sobre
cualquier nodo: la puerta, el orquestador, las personas, `seams`, el
verificador, la política y el cupo de lo publicado. Se mide lo que el banco ya
sabe medir, la persona `correctness` y sus diales; el resto queda como texto
(D9). Hay dos entradas:

- **Una corrida del gold set.** El analista sabe por qué falló cada etiqueta.
- **Una ejecución real, bajo demanda.** Una persona elige una review de un PR
  real y pide el análisis. No hay etiquetas: el analista juzga por su cuenta.

Hoy la corrida ([ADR-0071](../../../adr/0071-corridas-del-gold-set.md)) ya guarda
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
  ([ADR-0066](../../../adr/0066-gold-set-sintetico.md)): un caso que nace de una
  review real reproduce el patrón con código escrito para la medida.
- Un bucle que itere solo hasta mejorar. Una pasada propone y mide; si hace
  falta otra, la lanza una persona.
- Medir propuestas de código. El analista las redacta; medirlas exige
  implementarlas.
- Escribir en `tests/eval/gold/`. Un caso propuesto es un borrador que una
  persona revisa y añade.
- LangSmith o cualquier otro servicio de evaluación externo.

## Decisiones

- **D1 (2026-12-23; ampliada el 2026-12-24).** El analista propone sobre
  cuatro cosas: la guía de cualquier rol con modelo (personas, `depth`, `intent`,
  `select`, `seams` y verificador), los diales de cualquier nodo, el código de
  cualquier nodo y los casos del gold set. Qué se mide de todo eso lo dice D9.
- **D2 (2026-12-23).** Propone y se mide solo. Cada propuesta medible se
  convierte en una configuración candidata, el banco la corre contra el modelo
  real y `compare()` da `mejora`, `empeora` o `no concluyente` frente a la
  fábrica. Una persona decide si la aplica.
- **D3 (2026-12-23).** El modelo del analista es un dial nuevo del motor `llm`
  (`llm_model_analista`), registrado como los demás roles. Como pasa con el
  verificador ([ADR-0042](../../../adr/0042-motor-y-modelo-por-review.md)), no
  puede ser el modelo del rol que se mide: no se juzga a sí mismo.
- **D4 (2026-12-23).** Además de una corrida del gold set, se puede analizar
  bajo demanda una ejecución real que no pertenece al gold set. Las propuestas
  medibles que salen de ella se miden igual, en el banco sobre el gold set.
- **D5 (2026-12-23).** Todo lo que el evaluador hace por consola se puede hacer
  también desde el escritorio: lanzar el análisis sobre una corrida o sobre una
  review, ver las sospechas y las propuestas, lanzar su medida y abrir las
  corridas que la midieron. Se apoya en el mecanismo de la
  [083](../083-gold-set-desde-el-escritorio/spec.md) (trabajos de evaluación en
  el worker y las pantallas del gold set), así que la 082 va después de la 083.
- **D6 (2026-12-24, pregunta 2).** Dos casos del gold set quedan apartados: el
  analista no ve sus causas ni sus etiquetas. El banco mide todos los casos y
  `compare()` da dos veredictos, uno sobre los casos vistos y otro sobre los
  apartados. Con dos casos la señal es débil, pero es lo único que distingue una
  mejora de un examen aprendido.
- **D7 (2026-12-24, pregunta 3).** La fábrica también se mide en vivo, una sola
  vez por análisis, y todas sus propuestas se comparan contra esa pasada. Con N
  propuestas medibles, un análisis cuesta N+1 pasadas en vivo y no 2N.
- **D8 (2026-12-24, pregunta 4).** El tope de gasto se cuenta en propuestas
  medibles por análisis, con un dial nuevo. Las que pasen del tope quedan como
  texto, con ese motivo. El aviso previo da las pasadas de caso exactas,
  (propuestas + 1) × casos, y una estimación de las llamadas al modelo, como el
  aviso de la 083: los lotes de cada caso, más el verificador si la candidata
  lo enciende. Con herramientas, el número exacto solo se sabe al terminar.
- **D9 (2026-12-24, pregunta 5; enmendada el mismo día).** El evaluador tiene
  que ayudar a mejorar todo el grafo, no solo los revisores, así que el analista
  lee todos los nodos y propone sobre cualquiera. Solo se mide lo que el banco
  ya sabe medir: la guía de `correctness` y los diales de `EvalConfig`
  (estrategia de diff, tamaño de lote, herramientas y verificador encendido o
  apagado). Una propuesta sobre otro rol o nodo (el orquestador, otra persona, la
  guía del verificador, la política o el cupo) se queda como texto, con sus
  citas y el motivo «el banco no mide este rol». La medida del grafo entero
  y un analista que la use está en la
  [088](../../088-evaluador-que-afina-el-grafo/spec.md), que sustituye a esta.
- **D10 (2026-12-24, pregunta 6).** Las grabaciones de las pasadas en vivo
  (fábrica y candidatas) se guardan como grabaciones candidatas de la 083 en
  Postgres, enlazadas a su corrida. Se pueden repetir en *replay* y promover
  desde el panel. Ninguna toca `tests/eval/gold/`.
- **D11 (2026-12-24, pregunta 7).** En la entrada B no se vuelve a correr el PR
  real con la candidata. El banco sobre el gold set hace de guardia y lo que se
  vio en el PR real queda como sospecha.
- **D12 (2026-12-24, pregunta 8).** Una ejecución del motor `claude` no se
  analiza: la consola y el escritorio lo rechazan y dicen por qué.
- **D13 (2026-12-24, pregunta 9).** En la entrada B, el modelo del analista
  tiene que ser del mismo proveedor del registro de modelos que los revisores de
  esa ejecución, según el `dial_snapshot` del hilo. Si no lo es, el análisis no
  arranca y dice por qué. La entrada A no tiene esta restricción, porque el gold
  set es sintético.
- **D14 (2026-12-24, pregunta 10).** Con todo el grafo en el alcance, D3 se
  aplica a todos los modelos de la foto, no solo al del rol sobre el que
  propone: el analista lee la salida de todos los nodos y juzga cuál falló. Si
  dentro del mismo proveedor (D13) no hay otro modelo, la entrada B no arranca y
  dice por qué.
- **D15 (2026-12-24, preguntas 11 y 12).** Qué casos se apartan es una lista
  fija y versionada junto al gold set. Cada caso tiene un rol propio, el rol
  para el que se escribió, y los siete de hoy son de `correctness`: se apartan
  los dos de D6. Si el gold set crece con casos de otros roles, se aparta además
  uno de cada rol que tenga al menos dos casos propios. Un caso apartado oculta
  todas sus etiquetas, también las de otros roles.
- **D16 (2026-12-24, pregunta 13).** Una propuesta medida tiene dos
  veredictos, uno sobre los casos vistos y otro sobre los apartados. La cabecera
  es `empeora` si alguno de los dos empeora, y `mejora` solo si mejoran los
  vistos y los apartados no empeoran. En cualquier otro caso sale `no
  concluyente`. El detalle enseña los dos. Es el mismo criterio que la
  conclusión de una corrida `banco`: manda el peor veredicto (ADR-0071).
- **D17 (2026-12-24, pregunta 14).** Para D3 y D14, dos modelos son el mismo
  si comparten proveedor y `api_model`, aunque tengan otro nombre en el registro
  u otros parámetros. En la fábrica, `deepseek-v4-flash-revisor` es el mismo
  modelo que `deepseek-v4-flash`. La regla del verificador (009 V2) no cambia.
- **D18 (2026-12-24, pregunta 15).** En la entrada B, si los roles de la
  ejecución usan modelos de más de un proveedor, el análisis no arranca y dice
  por qué. D13 solo se cumple con un único proveedor.

## Diseño o contrato

### Entrada A: una corrida del gold set

Una corrida cerrada cuya conclusión no sea `invalida`, identificada por su `id`
de `eval_runs`. Por cada caso, el analista recibe:

- las causas por etiqueta,
- los hallazgos publicados que no casaron y las trampas publicadas,
- la foto de la corrida (diales, hash y texto de la guía, `graph_shape`),
- el texto de la guía de cada rol de la foto (`correctness` y, si estaba
  encendido, el verificador).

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
evaluación candidata: la `EvalConfig` de la fábrica con los campos que cambia
la propuesta (la guía de `correctness`, con su hash, o unos diales de D9) y un
nombre propio. El banco la corre en vivo sobre los casos del gold set con el motor `llm` (nunca con
`claude`, como en la skill `goldset`). La fábrica se corre en vivo una vez por
análisis (D7) y cada candidata se compara con esa pasada, no con la grabación
versionada. La corrida queda guardada como cualquier corrida `banco`, con su
veredicto frente a la fábrica, partido en casos vistos y casos apartados (D6),
y una cabecera que resume los dos (D16).
Las compuertas de la guardia siguen mandando: un P0 que deja de salir o una
trampa publicada cuentan como fallo aunque el recall suba, también en un caso
apartado.

El análisis no mide más propuestas que las que marca su tope (D8). Las que
sobran se guardan como texto, con ese motivo. Las grabaciones de cada pasada
quedan como candidatas de la 083 (D10).

En la entrada B, el gold set puede no contener el fallo que vio el analista. Por
eso, para una propuesta que nace de una ejecución real, el banco funciona como
guardia: comprueba que no empeora y que no salta ninguna compuerta. Que arregle
lo que se vio en el PR real queda como sospecha; el PR no se vuelve a correr
(D11).

Para esto, el banco tiene que hacer dos cosas que hoy no hace:

- aceptar una guía que no es la del documento, cuando viene de una candidata con
  su hash (`banco.measure_cell` la rechaza);
- medir en vivo: hoy el modo `banco` solo repite grabaciones, y la medida en
  vivo (`live`) solo corre la fábrica.

### Salvaguarda contra el sobreajuste

Antes de medir una guía candidata, una comprobación determinista la rechaza si
contiene fragmentos `match` de las etiquetas o rutas de los ficheros de los
casos. Una guía que dice «busca el reembolso duplicado en `pedido.py`» no mejora
la review: se aprende el examen.

Además, el analista no recibe nada de los casos apartados (D6, D15): ni sus
causas, ni sus etiquetas, ni sus hallazgos. Qué casos se apartan es una
lista fija y versionada junto al gold set. Si fuera aleatoria, dos análisis no
se podrían comparar.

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
  análisis de esa ejecución. Si el hilo está podado, la review no ha terminado,
  es del motor `claude` (D12) o el proveedor del analista no es el de sus
  revisores (D13), el botón dice por qué no se puede.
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
  empeorar las reviews reales. La salvaguarda de fragmentos solo atrapa el caso
  burdo, y dos casos apartados dan una señal débil: un `mejora` en los vistos con
  `no concluyente` en los apartados no demuestra nada.
- **Ruido del modelo.** Aunque la fábrica y la candidata se midan en vivo en la
  misma pasada (D7), una `mejora` puede deberse a la variación entre llamadas.
  Una sola pasada no lo descarta.
- **Gasto.** Medir una candidata cuesta una pasada en vivo por cada caso, y la
  fábrica en vivo cuesta otra. Con un tope de 3, un análisis son 28 pasadas de
  caso más la llamada del analista. El tope (D8) lo acota, y el aviso previo da
  las pasadas y una estimación de las llamadas.
- **Un juez sin oráculo.** En una ejecución real, que el analista diga que un
  hallazgo es falso no lo hace falso. Sus sospechas se presentan como tales, y
  solo el banco mide una propuesta.
- **El código del cliente sale a otro modelo.** El analista lee el diff de un
  repositorio real. D13 impide que llegue a otro proveedor, pero sí lo lee un
  modelo más del mismo proveedor.
- **El hilo ya no está.** Una ejecución antigua puede estar podada y no se
  puede analizar.
- **Medida corta.** Sin la 088, el banco solo mide `correctness` y sus diales.
  Casi todo lo que el analista diga del orquestador, del verificador, de la
  política o del cupo se queda en texto, y lo juzga una persona.
- **Propuestas de código sin contraste.** Un diagnóstico de código puede sonar
  convincente y ser falso. Por eso va como texto con citas y no se mide.

## Criterios de hecho

- `make eval-analiza RUN=<id>` sobre una corrida con fallos devuelve propuestas
  que cumplen el contrato, cada una con citas válidas. Con un analista falso,
  los tests cubren los cuatro tipos y una propuesta que no cumple el contrato y
  se descarta con su motivo.
- `make eval-analiza REVIEW=<review_key>` sobre una ejecución real terminada
  devuelve sospechas citadas y propuestas. Una cita que no está en el hilo se
  descarta, con su motivo.
- Sobre una ejecución podada, en curso o del motor `claude`, con un analista
  de otro proveedor que sus revisores o con roles de más de un proveedor (D18),
  el análisis no arranca y dice por qué.
- La entrada del analista en la entrada A no contiene nada de los casos
  apartados. Cada propuesta medida tiene un veredicto para los casos vistos,
  otro para los apartados y la cabecera de D16.
- En un análisis, la fábrica se mide en vivo una sola vez, y todas las
  propuestas se comparan contra esa pasada.
- Las grabaciones de esas pasadas quedan como candidatas de la 083, enlazadas a
  su corrida, y se pueden repetir en *replay*.
- Una propuesta `guia` de `correctness` y otra `config` sobre un dial de D9 se
  convierten en candidatas y el banco las mide en vivo.
- Una propuesta sobre un rol o un nodo que el banco no mide (el orquestador,
  otra persona, la guía del verificador, la política o el cupo) se guarda sin
  medirse, con sus citas y el motivo «el banco no mide este rol».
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
- El analista no puede usar ninguno de los modelos de la foto (D14), tampoco
  un alias con el mismo proveedor y `api_model` (D17): el registro lo rechaza.
- Un análisis no mide más propuestas que su tope; las que sobran quedan como
  texto con ese motivo, y el aviso previo da el número de llamadas.

## Preguntas abiertas

Todas resueltas. De la 10 a la 15 salieron de ampliar el alcance al grafo
entero (D9) y de cruzar la spec con el banco y con el registro de modelos.

1. Resuelta el 2026-12-23: también desde el escritorio (D5).
2. Resuelta el 2026-12-24: se apartan dos casos, con veredicto propio (D6).
3. Resuelta el 2026-12-24: la fábrica se mide en vivo una vez por análisis (D7).
4. Resuelta el 2026-12-24: el tope se cuenta en propuestas medibles (D8).
5. Resuelta el 2026-12-24: el analista propone sobre todo el grafo, pero solo
   se mide lo que el banco mide hoy (D9). La 088 propone medir el grafo entero.
6. Resuelta el 2026-12-24: las grabaciones se guardan como candidatas de la 083
   (D10).
7. Resuelta el 2026-12-24: el PR real no se vuelve a correr (D11).
8. Resuelta el 2026-12-24: las ejecuciones del motor `claude` no se analizan
   (D12).
9. Resuelta el 2026-12-24: el analista tiene que ser del mismo proveedor que los
   revisores de la ejecución (D13).
10. Resuelta el 2026-12-24: distinto de todos los modelos de la foto (D14).
11. Resuelta el 2026-12-24: se aparta un caso por rol con al menos dos (D15).
12. Resuelta el 2026-12-24: cada caso tiene su rol propio; hoy se apartan los
    dos de `correctness`, y si el gold set crece, uno más por cada otro rol con
    dos o más casos (D15).
13. Resuelta el 2026-12-24: la cabecera es `empeora` si alguno de los dos
    veredictos empeora, y `mejora` solo con las condiciones de D16.
14. Resuelta el 2026-12-24: «el mismo modelo» quiere decir el mismo proveedor y
    el mismo `api_model` (D17).
15. Resuelta el 2026-12-24: con roles de más de un proveedor, la entrada B no
    arranca (D18).
