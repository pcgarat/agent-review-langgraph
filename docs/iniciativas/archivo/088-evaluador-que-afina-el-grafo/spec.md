Última modificación: 2026-12-31 | Creado: 2026-12-24

# El evaluador afina el grafo entero

> **Estado:** implementada (2026-12-27, PR #138)
>
> **Implementada:** 2026-12-27. El harness y la grabación completa en `tests/eval/harness.py`; el barrido en `tests/eval/barrido.py`; el examen por nodo en `tests/eval/examen.py`; las candidatas de configuración en `tests/eval/candidata.py` y `tests/eval/candidatas/`; los casos apartados en `src/agent_review/eval_heldout.py`; el maestro en `src/agent_review/maestro.py`; las guías de `depth`, `intent` y `select` en `src/agent_review/personas/`; la skill en `.agents/skills/afinar-grafo/`.

## Objetivo

Tener un evaluador que mejore cualquier parte del grafo `llm` con números:
cuántos revisores se despachan y cuáles, la guía y el modelo de cada persona,
el verificador, la política, el cupo y los parámetros de lectura (estrategia
de diff, lotes, herramientas, presupuestos). Para cada cambio tiene que decir si
mejora la review, en qué nodo y a qué coste, y dejarlo listo para que una
persona lo apruebe.

Son dos piezas:

- **La medida**, en el repo: graba una vez todo lo que el grafo podría hacer
  sobre cada caso, prueba sobre esa grabación las variantes que no necesitan
  modelo, y mide cada nodo por separado, con repeticiones para conocer el ruido.
- **El analista**, que es Claude Code con una skill del repo. Lee las corridas y
  las trazas, forma una hipótesis, la aplica en una rama, la mide con la pieza
  anterior, itera y abre un PR con el informe.

Hoy no se puede hacer bien por tres motivos:

- El banco solo mide `correctness`, con un único revisor y sin orquestador
  (`tests/eval/banco.py`, `ROLE = "correctness"`).
- Cada variante cuesta una pasada en vivo de la review entera, y una sola
  pasada no separa una mejora del ruido entre llamadas.
- Con siete casos y una nota para la review entera, no se sabe qué nodo ganó o
  perdió.

Recoge lo que planteaba la 087 (el banco mide el grafo entero), que se borró
el 2026-12-24 sin llegar a código, y sustituye a la
[082](../082-evaluador-que-propone/spec.md) (D9).

## No-objetivos

- Aplicar nada solo. El analista trabaja en una rama y abre un PR; nunca toca
  `main`, los diales de Postgres ni `tests/eval/gold/`, y nunca hace merge.
  **Enmienda del 2026-12-31:** la [090](../../090-analista-desde-el-escritorio/spec.md) lo cambia
  para las sesiones del escritorio, si una persona sube el nivel de autonomía. De
  fábrica sigue sin aplicarse nada.
- Un analista dentro del producto (pantallas, migración, modelo del registro).
  Ese era el camino de la 082. Aquí el analista es Claude Code.
- Medir el motor `claude`. El evaluador afina el motor `llm`; el motor `claude`
  solo aparece como maestro que sugiere casos (D8).
- Medir con el motor `claude`. La medida usa siempre el motor `llm`, como manda
  la skill `goldset`.
- Medir `fix_dispatch`, `hitl`, `notify`, `notify_fix` ni `publish_fix`: no
  cambian lo que se publica, o el gold set no tiene con qué comprobarlos.
- Copiar código de PR reales al gold set
  ([ADR-0066](../../../adr/0066-gold-set-sintetico.md)).

## Decisiones

- **D1 (2026-12-24).** El analista es Claude Code, guiado por una skill
  versionada en `.agents/skills/afinar-grafo/`. Tiene el repo, puede cambiar
  guías, diales y código en una rama y correr la medida. Así también se miden
  las propuestas de código, que en la 082 se quedaban en texto.
- **D2 (2026-12-24).** **Grabación completa.** Por cada caso se graba una vez,
  en vivo, todo lo que el grafo podría hacer: `depth`, `intent` y `select`;
  todas las personas que la puerta admite para ese diff, se elijan o no; `seams`
  si aplica; y el verificador sobre **todos** los candidatos de `merged`, sin
  tope. Se guarda como grabación candidata de la
  [083](../083-gold-set-desde-el-escritorio/spec.md) y se promueve como
  cualquier otra.
- **D3 (2026-12-24).** **Barrido sin coste.** Una variante que solo elige entre
  salidas ya grabadas se mide sobre la grabación completa, sin llamar al
  modelo: el roster (qué personas entran), la política de `depth` y `select`
  vista como subconjunto, `merge`, `verifier_max_findings` y su umbral,
  `severity_gate`, `PUBLISH_QUOTA` y el tope de inline. El harness acepta esos
  valores como parámetros. Es el lugar donde se responde «muchos o pocos
  revisores». La rejilla, el `depth` y el veredicto del verificador los
  precisan D16–D18.
- **D4 (2026-12-24).** **Un examen por nodo.** Cambiar la guía o el modelo de
  un nodo sí exige llamadas en vivo. Entonces solo ese nodo va en vivo y lo que
  tiene delante se reproduce desde la grabación completa: el roster no varía
  entre la fábrica y la candidata. Cada nodo tiene su examen y sus métricas
  (ver «Exámenes por nodo»).
- **D5 (2026-12-24).** **El ruido se mide antes de afirmar.** Una medida en
  vivo se repite *k* veces (3 por defecto) para la fábrica y para la candidata.
  La variación entre pasadas de la fábrica es el umbral: una diferencia menor
  sale `no concluyente`, y un rol con menos etiquetas que un mínimo sale
  `muestra insuficiente`, sin veredicto.
- **D6 (2026-12-24).** **El coste es una métrica.** Todo informe da llamadas y
  tokens junto a recall, precision y trampas. Un cambio que sube el recall
  solo porque gasta más (más personas, más cupo, más verificación) se presenta
  como un punto de la curva calidad/coste, no como `mejora`.
- **D7 (2026-12-24).** **Casos apartados.** Una parte fija y versionada de los
  casos no la ve el analista. El veredicto se da sobre los vistos y sobre los
  apartados, y manda el peor, como en la 082 D16. Cómo se ocultan al agente lo
  dice D11.
- **D8 (2026-12-24).** **El gold set crece con un maestro.** Sobre PR que una
  persona elige, se corre el motor `claude` y se comparan sus hallazgos con los
  del motor `llm`. Cada diferencia es una pista: un defecto que el `llm` no vio
  o ruido que publicó. Una persona confirma la pista y el analista redacta un
  caso sintético con ese patrón. La persona lo añade.
- **D9 (2026-12-24, pregunta 1).** Esta iniciativa sustituye a la 082. Lo que
  valía de ella queda aquí: los casos apartados con veredicto doble (D7) y la
  salvaguarda de fragmentos `match` en las guías.
- **D10 (2026-12-24, pregunta 2).** Claude Code puede leer código de PR reales:
  el del maestro (D8) y el de una review real que una persona elija para
  analizar. Siempre bajo demanda, sobre el PR que elige una persona; nunca en
  todas las reviews. Lo que vea en un PR real es una pista: el cambio se mide en
  el gold set, y el PR no se vuelve a correr con la candidata.
- **D11 (2026-12-24, pregunta 3).** Los casos apartados no viven en el repo.
  Se guardan en Postgres, como las grabaciones candidatas de la 083, con su
  versión, y solo los lee el `eval-worker`. Los siete casos de hoy están en el
  historial de git, así que no sirven: los apartados son casos nuevos que nunca
  entran en el repo. El analista pide una medida sobre
  los apartados y recibe solo cifras agregadas y el veredicto: nunca etiquetas,
  hallazgos, causas ni código de esos casos. La skill prohíbe consultarlos y la
  configuración de Claude Code deniega las órdenes que los leen. Un agente con
  acceso a la máquina podría saltárselo; esto evita que los vea por accidente y
  deja rastro si los busca, y la revisión humana del PR sigue siendo la última
  barrera.
- **D12 (2026-12-24, pregunta 4).** La señal de producción (comentario
  resuelto, respondido o ignorado, fix aceptado) va en una iniciativa aparte.
  Toca el adaptador del VCS, un almacén y la ficha, y no bloquea la medida sobre
  el gold set. Cuando exista, el informe del analista la añade como otra
  columna.
- **D13 (2026-12-24, pregunta 5).** Las guías de `depth`, `intent` y `select`
  pasan a ser documentos de fábrica del repo, en `src/agent_review/personas/`,
  editables como la del verificador. Su contenido inicial es el extracto que
  arma hoy `orchestrator.step_guide`. La copia de la skill en `image/claude/`
  no se toca: la sigue usando el motor `claude`. La decisión lleva su ADR.
- **D14 (2026-12-24, pregunta 6).** Una sesión del analista no tiene tope de
  gasto. Cada medida en vivo avisa antes del número de llamadas, y el informe da
  el gasto real. **Enmienda del 2026-12-31:** las sesiones de la [090](../../090-analista-desde-el-escritorio/spec.md)
  sí tienen tope, por sesión y por día, porque no hay nadie delante.
- **D15 (2026-12-24, enmienda).** Barrido y examen solo por CLI. El escritorio
  no gana pantalla nueva para ellos. **Enmienda del 2026-12-31:** el escritorio
  enseña los de las sesiones de la [090](../../090-analista-desde-el-escritorio/spec.md).
- **D16 (2026-12-24, enmienda).** La rejilla del barrido es uno a uno, no el
  producto cartesiano. Ejes: roster, `verifier_max_findings`, umbral del
  verificador, `severity_gate`, `publish_quota` y tope de inline. Roster:
  fábrica, roster entero de la puerta, y dejar fuera o meter una persona cada
  vez.
- **D17 (2026-12-24, enmienda).** En el barrido de roster no se invalida por
  cambio de `id` del representante ni se re-sirve `ReplayLlm` del verificador
  por huella. Se adjunta el `VerificationResult` grabado del mismo grupo de
  merge (mismas reglas que `_merge_groups` / `_merge_key`). Bajar
  `verifier_max_findings` o el umbral solo elige a quién se adjunta; el resto
  queda `unverified`. Es una aproximación respecto de producción, donde se
  re-verificaría al nuevo representante. Sin match o grupo ambiguo, la variante
  sale `invalida` con su motivo. El examen del verificador no depende de esto:
  el verificador va en vivo y el roster queda fijo.
- **D18 (2026-12-24, enmienda).** Una variante con `depth` `lite` o `focused`
  sale `invalida`. El barrido de roster corre sobre el camino `full`.
- **D19 (2026-12-24, enmienda).** La grabación completa se hace primero solo
  de `s-reembolso`; los otros seis casos, después de que el barrido sepa
  adjuntar veredictos.
- **D20 (2026-12-24, enmienda).** El ADR de esta medida es uno nuevo, 0081,
  que amplía el [0071](../../../adr/0071-corridas-del-gold-set.md). El 0071 no se
  reescribe.
- **D21 (2026-12-27, enmienda).** El veredicto de un examen es el conjunto: suma
  las etiquetas de los casos medidos, pasada a pasada, y ahí se aplica el mínimo
  de D5. Un caso que no se puede medir sale de los dos lados y se nombra. Un
  fallo del proveedor en el nodo en vivo invalida el caso; no puntúa como «no
  encontró nada».
- **D22 (2026-12-27, enmienda).** En el examen del orquestador las personas no
  corren: `intent` va en vivo y entra en su prompt, así que sus llamadas grabadas
  no casarían. El roster no depende de lo que encuentren, y su coste es el de la
  grabación completa.
- **D23 (2026-12-27, enmienda).** Un hallazgo repetido de un defecto esperado es
  un verdadero para el examen del verificador, y uno tolerable no puntúa.
- **D24 (2026-12-27, enmienda).** Una grabación completa en la que el
  verificador falló o cerró sin veredicto no vale.

## Diseño o contrato

### Las piezas

```mermaid
flowchart LR
    gold["gold set<br/>casos vistos + apartados"] --> full["grabación completa<br/>(D2, en vivo, una vez)"]
    full --> sweep["barrido sin coste<br/>(D3)"]
    full --> exam["examen por nodo<br/>(D4, en vivo, k pasadas)"]
    sweep --> report["informe<br/>por nodo y review entera<br/>calidad + coste"]
    exam --> report
    report --> analyst["analista<br/>Claude Code + skill"]
    analyst -->|"rama: guía, dial o código"| exam
    analyst -->|"PR con informe"| human["persona"]
    teacher["maestro<br/>motor claude en PR reales"] -->|"pistas"| human
    human -->|"caso sintético"| gold
```

### Exámenes por nodo

| Nodo | Qué se mide | Métricas |
|---|---|---|
| Orquestador (`depth`, `intent`, `select`) | El roster que elige frente al roster útil: las personas que, en la grabación completa, encontraron algo confirmado | Recall del roster, personas despachadas, coste |
| Cada persona | Sus etiquetas (`subset` = su rol) en los casos donde se despachó, con el roster fijo (D4) | Recall, precision, trampas, recall único (lo que ninguna otra encontró) |
| `seams` | Etiquetas de costura entre grupos | Recall, precision |
| Verificador | Pares hallazgo → verdad: etiquetas casadas (verdaderos), trampas y hallazgos sin etiqueta de casos revisados (falsos) | Trampas refutadas, verdaderos refutados por error, coste |
| `policy`, cupo, inline | Barrido sin coste (D3) | Recall y precision de lo publicado, trampas publicadas |
| Lectura (`llm_diff_strategy`, lotes, herramientas, presupuestos) | Pasadas en vivo con la variante | Curva calidad/coste |

Cada etiqueta perdida lleva su causa, extendida desde la de hoy
(`eval_runs._cause`, [ADR-0071](../../../adr/0071-corridas-del-gold-set.md)): a
las de ahora se suman `verificador`, `politica` y `cupo`.

### El analista

La skill `afinar-grafo` le da a Claude Code un procedimiento fijo:

1. Lee la última corrida, la grabación completa y, si hace falta, las trazas.
   También puede partir de una review real que elija una persona (D10).
2. Elige un nodo y escribe una hipótesis con su cita (etiqueta, hallazgo o
   traza).
3. Aplica el cambio en una rama o worktree: guía, dial o código.
4. Mide con el examen de ese nodo y con la review entera (D4, D5), vistos en
   local y apartados en el `eval-worker` (D11). Sin tope de gasto (D14).
5. Si no mejora, lo dice y vuelve a 2 o para. Si mejora, abre un PR con el
   informe: hipótesis, cambio, tabla antes/después por nodo y por review entera,
   vistos y apartados, coste.

Varios nodos se pueden afinar en paralelo, una rama por nodo. La skill rechaza
una guía que contenga un fragmento `match` de una etiqueta o una ruta de un
caso, como la salvaguarda de la 082. El fragmento cuenta como palabra o frase
entera, y no si la guía de fábrica de ese rol ya lo trae.

### Lo que se graba y dónde

La grabación completa y las de cada examen son grabaciones candidatas de la
083, enlazadas a su corrida. Una grabación de antes de esta iniciativa sigue
valiendo para la configuración de hoy (`correctness` sin orquestador); para
otra configuración, la medida sale `invalida` con su motivo y no rompe.

### Candidata de configuración (contrato, AF19)

Un fichero `tests/eval/candidatas/<nombre>.yaml` declara solo las claves que
cambian: `guias` (`guide` para personas y para `depth`/`intent`/`select`;
`system` e `instructions` para el verificador), `modelos` y `diales` de
`Settings`. Se rechaza un rol desconocido, una guía vacía, un fragmento
`match` de una etiqueta o una ruta de un caso. `fixer` y `cli` no entran. Los
textos, los diales y los modelos pasan las reglas de publicarlos, antes de la
primera llamada. El overlay real es AF19; el harness ya acepta `Settings`
inyectados.

### Barrido (contrato, D16–D18)

`make eval-barrido` recorre la rejilla uno a uno sobre la grabación completa.
El harness acepta `publish_quota` y `Settings` overlayados; el motor del
barrido no vive en `harness.py`.

## Riesgos

- **El analista ve el examen.** Claude Code lee `tests/eval/gold/` y sus
  etiquetas, así que puede aprenderse los casos vistos. Los apartados (D11)
  detectan eso, pero no impiden que un agente decidido los busque. La revisión
  humana del PR es la última barrera.
- **Ruido.** Aun con *k* pasadas, siete casos dan poca señal. Por eso el gold
  set tiene que crecer (D8) antes de afinar guías finas.
- **Gasto.** La grabación completa cuesta, por caso, una llamada por persona
  admitida más una por candidato verificado. Se paga una vez por versión de
  guías; los barridos de D3 son gratis. Sin tope por sesión (D14), solo el
  aviso previo frena una sesión que itera mucho.
- **Grabaciones que caducan.** Cambiar la guía de un nodo invalida sus llamadas
  y las de los nodos que dependen de su salida. Tras cambiar `intent` o
  `select`, hay que regrabar casi todo.
- **Código del cliente.** El maestro (D8) y el análisis de una review real
  envían código de un repositorio real a Anthropic. Se acepta (D10), solo para
  los PR que elige una persona.
- **Optimizar el examen y no la review.** Las métricas del gold set no son la
  utilidad en los PR reales. Hasta que exista la señal de producción (D12), no
  hay contraste.
- **Guías del orquestador que divergen.** Con D13, el motor `llm` y el motor
  `claude` dejan de compartir el texto del orquestador. Una mejora en uno no
  llega al otro.

## Criterios de hecho

- `make eval-completa` graba la grabación completa de un caso o de todos, como
  candidata de la 083, y avisa del número de llamadas antes de lanzarse.
- `make eval-barrido` mide sin red, uno a uno, los ejes de roster,
  `verifier_max_findings`, umbral del verificador, `severity_gate`,
  `PUBLISH_QUOTA` y tope de inline, y da una tabla con calidad y coste por
  variante, por nodo y para la review entera. El roster recorre la fábrica, el
  de la puerta y dejar fuera o meter una persona cada vez.
- Para cada persona, el barrido da su recall único y su coste, que es la tabla
  con la que se decide si sobra o falta.
- El examen del verificador mide una guía o un modelo candidatos en vivo, con
  el resto del grafo reproducido, y da trampas refutadas y verdaderos refutados.
- Una medida en vivo se repite *k* veces; un veredicto dentro del ruido sale
  `no concluyente` y un rol con pocas etiquetas sale `muestra insuficiente`.
- Cada etiqueta de una corrida tiene su causa, incluidas `verificador`,
  `politica` y `cupo`.
- Los casos apartados están en Postgres y no en el repo; una medida sobre ellos
  corre en el `eval-worker` y devuelve solo cifras agregadas y el veredicto.
- Las guías de `depth`, `intent` y `select` son documentos de fábrica del repo;
  una candidata con una de ellas cambiada se mide, y la copia de la skill en
  `image/claude/` sigue intacta.
- El analista puede partir de una review real elegida por una persona, y su
  propuesta se mide sobre el gold set.
- La skill `afinar-grafo` lleva a Claude Code desde una corrida hasta un PR con
  el informe, sin tocar `main`, los diales de Postgres ni `tests/eval/gold/`.
- Al menos un PR real del analista: una propuesta sobre un nodo que no sea
  `correctness`, con su informe.

## Preguntas abiertas

Todas resueltas.

1. Resuelta el 2026-12-24: sustituye a la 082 (D9).
2. Resuelta el 2026-12-24: Claude Code puede leer código de PR reales, bajo
   demanda (D10).
3. Resuelta el 2026-12-24: los apartados viven en Postgres y solo los mide el
   `eval-worker` (D11).
4. Resuelta el 2026-12-24: la señal de producción va en una iniciativa aparte
   (D12).
5. Resuelta el 2026-12-24: las guías del orquestador pasan a documentos de
   fábrica del repo (D13).
6. Resuelta el 2026-12-24: sin tope de gasto (D14).
