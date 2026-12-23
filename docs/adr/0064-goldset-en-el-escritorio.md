# ADR-0064 — El gold set se lanza desde el escritorio como reviews

- **Estado:** Aceptado (el recall del lanzamiento, enmendado el 2026-12-12 por [ADR-0071](0071-corridas-del-gold-set.md); el punto 4, enmendado el 2026-12-24 por [ADR-0078](0078-el-gold-set-se-opera-desde-el-escritorio.md): el matcher, la guardia y la comparación también se corren desde el escritorio)
- **Fecha:** 2026-12-08

## Contexto

El gold set vive en `tests/eval/` y solo se corre con `make eval`: el harness
arma el grafo en el proceso, con un `LlmPort` de replay o en vivo, y escribe un
informe. Ese proceso no deja hilo en el checkpointer, así que el escritorio no
tiene ficha que abrir.

Quien quiere ver cómo revisan los modelos publicados un caso ya auditado no
tiene más superficie que la consola. La ficha de una review ya enseña el grafo,
el gasto y la salida ([ADR-0062](0062-ficha-de-la-review.md)).

El caso declara el repo y el PR reales de los que se sacó. Encolarlo con esa
identidad haría que el worker llamara al VCS del despliegue y pudiera comentar
en ese PR. El SHA del caso no cambia: un `pipeline_id` fijo convertiría el
segundo clic en un no-op, porque el hilo ya estaría terminado
([ADR-0005](0005-identidad-de-la-ejecucion.md),
[ADR-0029](0029-lanzamiento-desde-el-panel.md)).

## Decisión

1. **Un caso lanzado es una review.** `POST /api/goldset/launch` encola un
   `ReviewRequest` por cada directorio de `tests/eval/` que tenga `labels.yaml`
   y `diff.patch`. `repo` es `goldset/<directorio>`, no el repo de las
   etiquetas. `engine` es `llm`. `head_sha` y `base_sha` salen del caso. El
   `pipeline_id` es `gold-` y ocho hexadecimales nuevos en cada clic. La
   respuesta trae `review_key` porque el SHA ya se conoce.
2. **El worker no usa el VCS del despliegue.** Monta un adaptador que sirve el
   diff y los árboles `fixtures/head` y `fixtures/base`. Los `post_*` no salen
   del proceso. El canal de avisos no se llama. El techo de esa ejecución es
   `report`, aunque el dial publicado sea otro: no se encola un arreglo contra
   un repo que no existe. El dial publicado no se modifica.
3. **Las herramientas leen el árbol del caso**, no el sandbox. El caso no es un
   remoto que el runner pueda clonar.
4. **La ficha es la de cualquier review.** El escritorio abre la primera en el
   panel principal y el resto en pestañas, y el listado se vuelve a leer. No
   hay una pantalla de recall. El matcher y el baseline siguen en `make eval`.
5. **La imagen de la aplicación copia `tests/eval`.** Sin eso, el contenedor no
   tiene caso que servir. `web` y `worker` tienen que desplegarse juntos: un
   worker anterior ignoraría `goldset` e intentaría revisar `goldset/<caso>` en
   el VCS real, que no existe.

## Consecuencias

- Cada lanzamiento gasta tokens de los modelos publicados del motor `llm`. Si
  el motor publicado es `claude`, esta ejecución no lo usa: el gold set mide el
  grafo `llm` ([ADR-0037](0037-la-skill-con-un-backend-ajeno.md)) y Claude
  clonaría un remoto que no está.
- Una corrida del escritorio no actualiza `expected_report.json`. Desde el
  2026-12-12 el lanzamiento abre una corrida y el worker puntúa `merged` al
  terminar ([ADR-0071](0071-corridas-del-gold-set.md)). `make eval` sigue
  siendo la guardia.
- El segundo clic no reutiliza el hilo. Son dos fichas y dos gastos.
- Un caso que no carga va a la DLQ sin reintento: el directorio no va a
  arreglarse solo.

## Alternativas descartadas

- **Correr el harness dentro de `web` y pintar un informe.** La ficha ya existe
  para un hilo del worker. Otra pantalla se desviaría de ella, y `web` no debe
  llamar al modelo.
- **Usar el repo y el PR de `labels.yaml`.** El worker comentaría en el PR real
  o chocaría con el repo admitido del despliegue.
- **Un `pipeline_id` fijo.** El SHA no cambia y el segundo clic no haría nada.
- **Replay de `recorded.json` en el panel.** Mide el pasado. Quien lanza desde
  el escritorio quiere los modelos publicados ahora. El replay sigue siendo el
  de CI.
- **Respetar el motor publicado cuando es `claude`.** No hay remoto que clonar
  y el gold set no mide ese motor.
