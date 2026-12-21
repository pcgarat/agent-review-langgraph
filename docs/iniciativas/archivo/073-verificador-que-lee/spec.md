Última modificación: 2026-12-21 | Creado: 2026-12-12

# El verificador lee antes de juzgar

> **Estado:** implementada (2026-12-12)
>
> **Implementada:** 2026-12-21. Bloques A–E en `src/agent_review/adapters/llm_verifier.py`, `domain/models.py`, `policy/engine.py`, `graph/build.py`, `worker/main.py` y `ranking.py`; bloque H publicado desde la ficha (revisión 44 de `panel_config`: `require_verified_for: [P0, P1, P2]`, `on_unverified: hold`, `degrade_to: step`).

## Objetivo

Que lo que llega al comentario del PR haya pasado por un verificador que leyó
el código, y que lo que no pudo leer no se presente como comprobado.

En el [PR 107](https://github.com/pcgarat/agent-review-langgraph/pull/107) se
publicaron 65 hallazgos. Contrastados uno a uno con el commit revisado
(`196f918`), 6 son defectos reales, los seis P3. Hay 28 falsos, 6 condicionales
que resultan falsos al leer al llamador, 19 que no son defectos (huecos de
test, estilo, coste) y 5 duplicados. En unos 55 de los 65, el código que zanja
el hallazgo está en el propio PR.

El nodo `verify` estaba encendido (`glm5.3-flash`, tope 20) y no sirvió de
filtro:

- **No leyó nada.** La review tenía 2 000 000 tokens de presupuesto y gastó
  3 625 860. Las personas lo agotaron antes de `verify`. `reserve` devolvió
  falso y `run_tool_loop` forzó el turno final desde el primero, sin
  herramientas. `tool_usage.verify` da 0 turnos y 0 ficheros leídos en las 20
  llamadas, y los motivos dicen «sin acceso a herramientas». `correctness`
  también terminó con 0 turnos.
- **Confirmó tres falsos.** Los tres `verified_grounded` (nodo sin
  `entered_at`, persona con `executed` desconocido y SSE sin backoff) caen al
  leer `trace.py:188`, `trace.py:701` y `reasoning.py:68`. El verificador citó
  líneas del hunk, que cuentan como servidas, y eso basta para pasar
  `_adjudicate`.
- **No pudo refutar.** En varios motivos el modelo escribió una refutación («el
  mecanismo alegado no existe», «es la decisión de diseño explícita del
  cambio», «la lista de ficheros incluye los tests»), pero sin una cita servida
  `_adjudicate` la baja a `unproven`. Es la regla correcta. Sin lectura no hay
  refutación posible.
- **Cerró cinco sin llamar al modelo.** El revisor citó `worker/main.py` y
  `/api/reviews/org/repo` en `unread_cited`. `_exists` no encuentra esas rutas
  y `verify` devuelve `unproven` en el acto.
- **`unproven` se publica.** Con `on_unverified: degrade`, un P1 sin
  verificar baja a P3 y sale en el comentario. Así acabaron 9 de los 10 P1.
  Un P2 sin verificar sale tal cual, porque el umbral del YAML es `P0, P1`.

Nadie se enteró: el comentario no dice que el presupuesto se agotó ni que el
verificador no leyó.

## No-objetivos

- Cambiar el reparto en lotes. Que el llamador quede en otro lote es la causa
  de muchos condicionales (D37 en [arquitectura §7](../../../arquitectura.md)),
  pero es otro cambio.
- Redactar el texto publicado. Eso es [072](../../072-informe-del-hallazgo/spec.md).
- Cambiar el cupo del comentario. Eso es [071](../../071-comentario-con-cupo/spec.md).
- Tocar la regla de `_adjudicate`. Un veredicto sin cita servida sigue siendo
  `unproven`. Lo que cambia es que el verificador pueda leer.
- Elegir el modelo del verificador. Lo decide la operación con el dial
  `llm_model_verifier`.
- Cambiar el verificador del motor `claude`. Su skill tiene su propia
  validación.

## Decisiones

1. **El verificador tiene presupuesto propio.** Usa un contador aparte, con
   otro prefijo de clave, como ya hace el fix (017 B11). Un dial nuevo,
   `verifier_budget_tokens`, fija su total. Las personas dejan de poder
   gastarlo. `llm_budget_tokens_per_pr` sigue siendo el tope de personas y
   orquestador.
2. **Sin turno con herramientas no hay llamada.** Si `verify` no puede
   reservar ni el primer turno, el hallazgo queda `unproven` con el motivo
   «sin presupuesto para leer», sin llamar al modelo. Un veredicto escrito sin
   poder leer gasta tokens y no informa.
3. **Las rutas abreviadas se resuelven contra el diff.** Antes de `_exists`,
   cada ruta de `unread_cited` se compara con las rutas del diff de la review.
   Si una sola acaba en ella (`worker/main.py` →
   `src/agent_review/worker/main.py`), se usa esa. Si ninguna o varias casan, o
   si no tiene forma de ruta de fichero, se ignora y no cierra el hallazgo.
   Solo una ruta resuelta que no existe en `head` cierra en el acto, como hoy.
   *(Enmienda del 2026-12-12, al aprobar.)* La regla es para las rutas
   abreviadas. Una ruta completa que no está en el diff pero existe en `head`
   (el llamador de otro fichero) se conserva tal cual: hay que leerla para
   confirmar, como hoy. Solo se ignora la que ni casa con el diff ni existe.
4. **`on_unverified: hold`.** El gate de
   [ADR-0024](../../../adr/0024-gate-de-severidad-en-la-politica.md) gana un
   tercer valor. Un hallazgo del umbral que acaba `unproven` después de leer
   sigue en `merged`, no se publica, no entra en `fix_dispatch` y cuenta en el
   recuento de la 071 como «sin verificar». `degrade` sigue siendo el valor
   por defecto para quien no cambie el YAML.
5. **El que no se pudo leer no se esconde.** Con `hold`, un `unproven` por
   falta de presupuesto (decisión 2) o por fallo del modelo se trata como
   `degrade`. El comentario dice cuántos quedaron así. Esconder un P0 porque el
   verificador no pudo trabajar sería peor que publicarlo degradado.
   *(Enmienda del 2026-12-12, al aprobar.)* Por lo mismo, si el rol
   `verifier` no tiene modelo, `hold` se comporta como `degrade` en toda la
   review: no hubo verificador que pudiera leer nada.
6. **El umbral se amplía a P2 en el YAML de este despliegue**
   (`severity_gate.require_verified_for: [P0, P1, P2]`). Es configuración,
   no código: el valor de fábrica no cambia. Con el tope
   `verifier_max_findings`, los candidatos se ordenan con el mismo criterio
   que el cupo de la [071](../../071-comentario-con-cupo/spec.md) (decisión 8),
   sin su primer escalón, que es el veredicto de este nodo: severidad, después
   personas distintas del bloque (071, decisión 7), después confianza, y
   fichero y línea para desempatar. Una sola función sirve a los dos nodos:
   se verifica lo que va a entrar. Los que el tope deja fuera quedan sin
   verificar y, con `hold`, no se publican. *(Decidido el 2026-12-12.)*
7. **El comentario avisa.** Si el presupuesto de las personas o el del
   verificador se agotó, el resumen lo dice en una línea, con cuántos
   hallazgos no se pudieron verificar.
8. Al aprobarse, un ADR nuevo extiende el 0024 con `hold`. No lo reescribe.

## Diseño o contrato

`build_verifier` (`worker/main.py`) recibe un `BudgetPort` construido con
`build_budget(settings, key_prefix=…)` y el total de `verifier_budget_tokens`.
`run_tool_loop` no cambia. `LlmVerifier.verify` comprueba antes de la primera
llamada que se puede reservar un turno. Si no se puede, devuelve `unproven`
con el motivo fijo de la decisión 2.

La resolución de rutas es una función pura:
`(cita, rutas_del_diff) -> ruta | None`. Vive al lado de `_unread_paths`.

`_validate_severity_gate` acepta `hold`. `PolicyEngine.decide`, con `hold` y
un `unproven` que no lleva el motivo de la decisión 2 ni el de fallo, decide
`PublicationMode.DROP` con `matched_rule="gate:hold"`. `_publish_review` ya
salta los `DROP`. La 071 cuenta esa regla aparte en el recuento.

Los motivos de la decisión 2 y del fallo del modelo son cadenas fijas que
`decide` reconoce. No se interpreta la prosa del verificador.

## Riesgos

- **Coste.** Verificar hasta 20 hallazgos leyendo puede costar unas diez veces
  lo de hoy (99 201 tokens sin leer). Sigue por debajo de lo que gastan las
  personas (3,19 M en el 107). El dial fija el techo.
- **`hold` esconde aciertos.** Un defecto real que el verificador no consigue
  probar no se publica. En el 107 ninguno de los 6 reales pasó por un
  verificador que leyera, así que no se sabe qué habría hecho con ellos. Se
  mide con el caso de precisión de la 070.
- **El verificador confirma lo que lee en el hunk.** Con lectura puede seguir
  confirmando un falso si no abre el fichero que lo refuta. La instrucción
  vigente ya pide leer `unread_cited` antes de confirmar. Esta spec no la
  cambia.
- **La foto de la ficha manda.** La review del 107 llevaba
  `node_prompts.verifier.instructions` publicado desde la ficha, en una
  versión sin `git_blame`. Quien publique otro texto puede quitar el protocolo
  de herramientas. Ya pasa con cualquier rol.

## Criterios de hecho

- Con el presupuesto de las personas agotado, `verify` sigue teniendo turnos
  con herramientas. Lo prueba un test con un `BudgetPort` lleno para la
  review y vacío para el verificador.
- Con el presupuesto del verificador agotado, no hay llamada al modelo y el
  resultado es `unproven` con el motivo «sin presupuesto para leer».
- `unread_cited = ["worker/main.py"]` con `src/agent_review/worker/main.py`
  en el diff resuelve a esa ruta. Con dos candidatas, o con
  `/api/reviews/org/repo`, la cita se ignora y el hallazgo pasa al modelo.
- Con `on_unverified: hold`, un `unproven` después de leer no aparece en el
  comentario ni en `fix_dispatch` y sigue en `merged`. Un `unproven` por
  presupuesto o por fallo se publica degradado.
- `on_unverified: degrade` publica el `unproven` un escalón más abajo
  (P1 → P2), y el YAML sin la clave también. Un `degrade_to` fijo (`P3`)
  sigue saltando a esa severidad, como hoy. *(Enmendado el 2026-12-12, al
  aprobar: decía «se comporta como hoy», que contradecía el escalón.)*
- El resumen dice cuántos hallazgos se quedaron sin verificar por
  presupuesto.
- `docs/operacion.md` §2 y la descripción del dial
  `llm_budget_tokens_per_pr` dicen que el verificador ya no comparte ese
  tope. *(Enmendado el 2026-12-12: `.env.example` ya no existe; los diales
  viven en la base desde la 040.)*

## Preguntas abiertas

Ninguna. Decidido el 2026-12-12:

- **El total de fábrica de `verifier_budget_tokens` es 800 000.** Son 40 000
  por hallazgo con el tope de 20 de este despliegue. Hoy, sin leer, cuesta unos
  5 000 por hallazgo (99 201 en 20); leyendo, la estimación de los riesgos es
  unas diez veces eso, así que los últimos candidatos pueden quedarse sin
  presupuesto. Como van ordenados por severidad, los que se pierden son los
  menos graves, y la decisión 7 lo avisa. Es un valor fijo, no una fórmula
  sobre `verifier_max_findings`: un dial calculado sería un segundo sitio que
  mantener. Se revisa con el gasto de las primeras reviews reales.
- **El orden de candidatos es el del cupo de la 071**, sin el escalón del
  veredicto (decisión 6). Si la 073 se implementa antes que la 071, la función
  de bloques y orden nace aquí y la 071 la reutiliza.
- `degrade` baja **un
escalón** (P0 → P1, P1 → P2, P2 → P3) en vez de saltar a `degrade_to: P3`. Un P1 sin
verificar no debe publicarse junto a lo más leve. Afecta a quien no adopte `hold`
(decisión 4) y a los `unproven` por presupuesto o fallo que la decisión 5 publica
degradados. La forma en el YAML se fija en el plan, y el ADR de la decisión 8 lo
recoge.
