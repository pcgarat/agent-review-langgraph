---
name: afinar-grafo
description: >
  Lleva a Claude Code de una corrida del gold set a un PR que afina un nodo
  del grafo llm: hipótesis, candidata, medida y informe. Usar al afinar el
  grafo, proponer un cambio de guía, dial o código a partir de una corrida,
  correr el barrido o el examen de un nodo, o abrir el PR del analista.
  Triggers: «afina el grafo», «afinar-grafo», «eval-barrido», «eval-examen»,
  «candidata», «examen del verificador», «informe del analista».
---

# Afinar el grafo

El analista es Claude Code. Esta skill es el procedimiento. La medida la
corre el repo; el motor de toda medida es `llm`. Cómo se corre y se lee el
gold set está en [goldset](../goldset/SKILL.md): no se duplica aquí.

El qué y el porqué están en la
[spec de la 088](../../../docs/iniciativas/088-evaluador-que-afina-el-grafo/spec.md).

## Prohibiciones

- No se toca `main`. El trabajo va en una rama o un worktree. No se hace
  merge.
- No se publican ni se editan los diales de Postgres (`node_prompts`,
  modelos, política, cupo). Un dial candidato va en el YAML de la rama.
  Llevarlo a producción lo hace una persona.
- No se escribe en `tests/eval/gold/`: ni casos, ni etiquetas, ni
  `recorded*.json`. `make eval-promover` escribe ahí; solo corre si una
  persona lo pide.
- No se consultan los casos apartados: ni la tabla, ni el almacén, ni un
  volcado, ni `make eval-apartar`. `.claude/settings.json` deniega esas
  órdenes. `make eval-apartados` es la única medida permitida: devuelve
  agregados y el veredicto. No se piden nombres, etiquetas, hallazgos,
  causas ni código de esos casos.
- No se cambia el dial `review_engine` ni se mide con el motor `claude`.
- No se editan las guías de fábrica en su sitio ni la copia de
  `image/claude/skills/`. Una guía o un dial candidatos van en
  `tests/eval/candidatas/<nombre>.yaml`.
- Una guía no lleva un fragmento `match` de una etiqueta ni una ruta de un
  caso. El cargador de la candidata la rechaza, salvo una palabra que la guía
  de fábrica de ese rol ya trae; no se intenta colarla.
- No se inventan flags. Solo existen las órdenes de abajo.

## Procedimiento

1. Lee la última corrida (`make eval`, replay sin red), la grabación
   completa (`recorded_completa.json`) y, si hace falta, las trazas de una
   review real que elija una persona. También puedes partir de esa review
   o de las pistas de `make eval-maestro` sobre un PR que elija una
   persona. Lo visto en un PR real es una pista: el cambio se mide en el
   gold set, y el PR no se vuelve a correr con la candidata.
2. Elige **un** nodo y escribe una hipótesis con su cita: etiqueta,
   hallazgo o traza. Varios nodos se afinan en paralelo, una rama por
   nodo.
3. Aplica el cambio en la rama: YAML de candidata, o código si la
   hipótesis es de código. Un cambio de código va en el mismo PR.
4. Mide. Vistos en local; apartados con `make eval-apartados`. Una
   variante que solo elige entre salidas ya grabadas se barre sin modelo.
   Cambiar la guía o el modelo de un nodo exige el examen de ese nodo.
   Cada medida en vivo avisa antes del número de llamadas. No hay tope de
   gasto por sesión; el informe da el gasto real.
5. Si no mejora, dilo y vuelve al paso 2 o para. `no concluyente` y
   `muestra insuficiente` no son mejora. Un cambio que sube el recall
   solo porque gasta más se presenta como un punto de la curva
   calidad/coste, no como mejora. Si mejora, abre un PR con el informe.

## Qué nodo y qué medida

| Nodo | Medida |
|---|---|
| Roster, `verifier_max_findings`, umbral del verificador, `severity_gate`, `publish_quota`, tope de inline | `make eval-barrido` (sin red) |
| Orquestador (`orchestrator`: `depth`, `intent`, `select`) | `make eval-examen NODO=orchestrator` |
| Una persona (`correctness`, `security`, …) | `make eval-examen NODO=<persona>` |
| `seams` | `make eval-examen NODO=seams` |
| Verificador | `make eval-examen NODO=verifier` |
| Lectura (`llm_diff_strategy`, lotes, herramientas, presupuestos) | `make eval LIVE=1` (gasta); curva calidad/coste |
| Review entera, fábrica | `make eval` |
| Apartados | `make eval-apartados` |

`NODO` es una persona, `orchestrator`, `verifier` o `seams`. El examen
fija `depth` a `full`. El barrido de roster corre sobre el camino `full`;
una variante con `depth` `lite` o `focused` sale `invalida`.

Hoy vale la `recorded_completa.json` de `s-reembolso`, `s-reintento`,
`m-pedido`, `m-sesion` y `l-nomina`. La de `l-inventario` hay que regrabarla y
falta la de `l-despensa`. Un caso sin grabación válida sale `invalida` con su
motivo.

El examen escribe un bloque por caso y, al final, el `conjunto`: ese es el
veredicto que cuenta, y ahí se aplica el mínimo de 5 etiquetas.

## Candidata

`tests/eval/candidatas/<nombre>.yaml` declara solo las claves que cambian.
El ejemplo del repo es de test, no una guía de producción:

```yaml
guias:
  select:
    guide: |
      Elige las personas de esta review de prueba.
      No copies etiquetas ni rutas del gold set.
diales:
  verifier_max_findings: 10
```

- `guias`: `guide` para personas y para `depth` / `intent` / `select`;
  `system` e `instructions` para el verificador.
- `modelos`: rol → modelo. `fixer` y `cli` no entran.
- `diales`: campos de `Settings` que no sean secretos. `node_prompts` y
  `models_registry` se declaran en `guias` o `modelos`.

`CANDIDATA=` en el examen es el nombre (sin `.yaml`) o la ruta.

## Órdenes

Replay de la fábrica, sin red:

```bash
make eval
```

Pasada en vivo de la review entera (lectura u otra variante que el
replay no cubre). Gasta; no se usa salvo para esa medida:

```bash
make eval LIVE=1
```

Barrido sin coste sobre la grabación completa:

```bash
make eval-barrido
make eval-barrido CASE=s-reembolso
```

Examen de un nodo (gasta modelo; avisa antes por stderr). `K` por defecto
es 3:

```bash
make eval-examen NODO=verifier CANDIDATA=<nombre>
make eval-examen NODO=verifier CANDIDATA=<nombre> CASE=s-reembolso K=3
```

Review entera de los vistos y de los apartados. Solo agregados y el
veredicto, el peor de los dos. Pide el stack. No toma `CANDIDATA=`: mide
el grafo de producción del árbol. Un cambio de código en la rama sí entra;
un YAML de candidata se mide en vistos con el examen.

```bash
make eval-apartados
```

Grabación completa, si falta y una persona pide pagarla. Avisa del mínimo
de llamadas, deja una candidata `gr-…` en Postgres. Hacerla oficial escribe
en `tests/eval/gold/` y no se hace sin que la persona lo pida. El escritorio
también commitea ese fichero; la consola no:

```bash
make eval-completa CASE=s-reembolso
make eval-promover CANDIDATA=gr-…
```

Pistas de un PR real que elija una persona. No llama al modelo. Pide el
stack:

```bash
make eval-maestro REPO=owner/nombre PR=42
make eval-maestro REPO=owner/nombre PR=42 COMMIT=1a2b3c
make eval-maestro REPO=owner/nombre PR=42 JSON=1
```

`make eval-apartar` carga apartados: es trabajo de una persona, no del
analista.

## Informe del PR

El cuerpo del PR lleva, en este orden:

1. **Hipótesis**, con su cita (etiqueta, hallazgo o traza).
2. **Cambio**: YAML, código, o ambos. Qué nodo.
3. **Tabla antes/después por nodo y por review entera**, en vistos y en
   apartados. En vistos: recall, precision, trampas y el veredicto del
   examen (`mejora`, `empeora`, `no concluyente`, `muestra insuficiente`,
   `invalida`). En apartados: las líneas `vistos:` y `apartados:` y el
   `veredicto:` de `make eval-apartados`. Manda el peor de los dos grupos.
4. **Coste**: llamadas y tokens, fábrica y candidata, en vivo y de la review
   entera. El examen da las dos líneas.

Sin esa tabla no se abre el PR. Si la medida de apartados no se pudo
correr, se dice; no se inventan cifras.
