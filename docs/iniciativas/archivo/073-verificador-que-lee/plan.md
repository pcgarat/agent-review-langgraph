Última modificación: 2026-12-12 | Creado: 2026-12-12

# Plan

## Overview

Cinco bloques. Los tres primeros arreglan el verificador; los dos últimos
cambian lo que se publica con su resultado:

1. **Presupuesto propio** (decisiones 1 y 2). `verify` gasta de un contador
   suyo, `budget:verify`, con el total del dial nuevo
   `verifier_budget_tokens`. Sin saldo para el primer turno no llama al
   modelo.
2. **Rutas abreviadas** (decisión 3). Una función pura resuelve cada ruta de
   `unread_cited` contra el diff antes de `_exists`.
3. **Orden de candidatos** (decisión 6). Nace aquí la función de orden que la
   [071](../../071-comentario-con-cupo/spec.md) reutiliza para su cupo, sin el
   escalón del veredicto.
4. **El gate** (decisiones 4, 5 y 8 y el escalón de las preguntas
   abiertas). `on_unverified: hold`, `degrade_to: step` y el ADR que extiende
   el 0024.
5. **El aviso** (decisión 7). Una línea en el resumen cuando un presupuesto
   se agotó.

Cierra el bloque H, que es configuración del despliegue y lo hace una
persona desde la ficha: `hold`, `step` y P2 en `severity_gate`.

## Decisiones de implementación

- **El contador del verificador es otra clave, como el del fix.**
  `VERIFY_KEY_PREFIX = "budget:verify"` vive junto a `FIX_KEY_PREFIX` en
  `adapters/budget_redis.py`. `build_budget` gana un argumento `total`; sin
  él sigue usando `llm_budget_tokens_per_pr`. `build_verifier` construye su
  presupuesto con el prefijo y `verifier_budget_tokens` en vez de recibir el
  de la review (`worker/main.py`, hoy `budget=review_budget`).
- **El panel no confunde los contadores.** `_BUDGET_SKIP_PREFIXES` del
  modelo de lectura gana `"verify:"`, igual que hoy salta `"fix:"`. `verify`
  deja de escribir `tokens_spent` (que es el gasto contra el contador de la
  review y alimenta `_remaining`) y sigue escribiendo `node_tokens`, que es
  el gasto total.
- **La comprobación previa reserva y devuelve.** Antes del bucle,
  `LlmVerifier.verify` reserva la estimación del primer turno (sistema y
  prompt, más `max_tokens`) con `reserve_tokens` y la devuelve en el acto con
  `release_tokens`. Si la reserva falla, no hay llamada. Entre la comprobación
  y el primer turno otro hallazgo puede gastar el saldo; entonces el bucle
  fuerza el final como hoy y el resultado es «sin veredicto». Es una carrera
  estrecha (verify recorre los hallazgos en serie) y no justifica cambiar
  `run_tool_loop`, que la spec deja igual.
- **Los motivos fijos son constantes de dominio.** `UNREAD_NO_BUDGET = "sin
  presupuesto para leer"` y `UNREAD_FAILED = "verificador fallo"` en
  `domain/models.py`, con una función `could_not_read(reason) -> bool` que
  reconoce el primero y el prefijo del segundo (el nodo añade el error tras
  dos puntos). `verify` y el motor usan las mismas constantes; nadie
  interpreta la prosa del modelo.
- **El motor recibe el motivo, no el resultado.** `PolicyEngine.decide` gana
  un argumento `unverified_cause: str | None`. `apply_policy` lo saca de
  `state["verifications"][id].reason` cuando el veredicto es `unproven`. Un
  hallazgo del umbral sin entrada en `verifications` (lo dejó fuera el tope)
  llega sin motivo y, con `hold`, no se publica (decisión 6). `Finding` no
  cambia: el contrato 007 no gana campos.
- **Sin verificador, `hold` es `degrade`.** `build_graph` sabe si hay puerto
  `verifier`. Si no lo hay, `apply_policy` pasa `UNREAD_NO_VERIFIER` como
  motivo y el motor lo trata como los de la decisión 5. Es la enmienda del
  2026-12-12 a esa decisión.
- **`hold` es un `DROP` con su regla.** `decide` devuelve
  `PublicationMode.DROP` con `matched_rule="gate:hold"`. `_publish_review` ya
  salta los `DROP` y `fix_dispatch` solo despacha lo publicado; un test lo
  fija. El hallazgo sigue en `merged`.
- **El escalón es `degrade_to: step`.** `degrade_to` acepta `step` además de
  `P0`…`P3`. Con `step`, la severidad baja una (P0 → P1, P1 → P2, P2 → P3;
  P3 se queda). Sin la clave, el valor es `step`. Un `P3` explícito sigue
  saltando a P3. El motivo dice «degradado un escalón a P2».
- **El valor de fábrica cambia sin tocar la migración.** Hoy
  `AUTONOMY_POLICY_SEED` es a la vez lo que escribió la migración 0005 y el
  valor de fábrica del dial `autonomy_policy`. Se separan: la semilla queda
  como estaba (es historia), y una constante nueva
  `AUTONOMY_POLICY_FACTORY` (la semilla con `degrade_to: step`) es la que usa
  `Settings`. «Restaurar valores» da `step`; un despliegue con la política ya
  escrita no cambia hasta que alguien la edite (bloque H).
- **Las rutas se resuelven en dos pasos.** La función pura
  `resolve_cited(cita, rutas_del_diff) -> str | None`, al lado de
  `_unread_paths`, devuelve la ruta del diff igual a la cita o la única que
  acaba en `/cita`. Sin forma de ruta de fichero (sin extensión, con `/`
  inicial o con espacios) devuelve `None`. Si devuelve `None`, `verify`
  pregunta a `_exists` por la cita literal: si existe (o no se sabe), se
  conserva; si no existe, se ignora (enmienda del 2026-12-12 a la decisión
  3). Solo una ruta resuelta contra el diff que `_exists` da por inexistente
  cierra el hallazgo.
- **El orden es una función pura en un módulo nuevo.** `ranking.py` expone
  `blocks(findings, sources)`, que agrupa por fichero las anclas a cinco
  líneas o menos (071, decisión 7), y `rank_key(finding, block_personas,
  *, with_verdict)`. `_verification_candidates` ordena con
  `with_verdict=False`: severidad, personas distintas del bloque (de
  `finding_sources` y los grupos del merge), confianza, fichero y línea. El
  tope sigue contando hallazgos, no bloques: el cupo de la 071 decide qué se
  pinta, y aquí se verifica lo que tiene opción de entrar.
- **El aviso sale del estado.** La línea del resumen usa `budget_exhausted`
  (las personas que se quedaron sin presupuesto, ya existe) y cuenta los
  `verifications` con `UNREAD_NO_BUDGET`. Va en `_orchestrator_lines`, junto
  a la línea del tope del verificador. Si la 071 retira ese bloque del
  comentario, mueve esta línea al recuento.

## Orden y dependencias

```mermaid
flowchart LR
  A["A · presupuesto propio"] --> D["D · gate"]
  B["B · rutas abreviadas"] --> D
  C["C · orden de candidatos"] --> D
  D --> E["E · aviso"]
  E --> H["H · YAML del despliegue"]
  H --> Z["Cierre"]
```

- A, B y C no dependen entre sí. Cada uno cierra con sus tests y su parte de
  los documentos vivos en el mismo commit.
- D necesita las constantes de A (los motivos que `hold` publica degradados).
- E necesita A (el motivo de presupuesto) y D (cuenta lo que `hold` publica
  degradado).
- H va después de que el código esté desplegado: un YAML con `hold` o `step`
  no arranca con el motor de hoy.
- Ningún bloque toca prompts. Los bloques A y B cambian lo que `verify`
  devuelve sin red, así que el *replay* de los casos grabados puede moverse:
  se comprueba con `make test` en cada bloque y, si cambia una huella, se
  regraba en el mismo commit.

## Checkpoints

- **A.** Con un `BudgetPort` de la review lleno y el del verificador vacío,
  `verify` hace turnos con herramientas. Con el del verificador agotado, no
  hay llamada y el resultado es `unproven` con «sin presupuesto para leer».
  El panel no muestra el contador `budget:verify:*` como una review.
  `docs/operacion.md` §2 y `docs/arquitectura.md` §3 y §5 al día.
  `make test` en verde.
- **B.** `worker/main.py` con `src/agent_review/worker/main.py` en el diff
  resuelve; con dos candidatas o con `/api/reviews/org/repo` la cita se
  ignora y el hallazgo pasa al modelo; una ruta completa fuera del diff que
  existe se conserva. `make test` en verde.
- **C.** El orden de candidatos es estable entre corridas y sigue
  severidad, personas del bloque, confianza, fichero y línea. `make test` en
  verde.
- **D.** Los criterios de `hold` y de `degrade` de la spec, con tests del
  motor y del grafo. ADR-0074 aceptado, `CONTEXT.md` (gate de severidad) y
  `docs/operacion.md` (claves de `severity_gate`) al día. `make test` en
  verde.
- **E.** El resumen dice cuántos hallazgos se quedaron sin verificar por
  presupuesto. `make ci` en verde.
- **H.** La política del despliegue lleva `require_verified_for: [P0, P1,
  P2]`, `on_unverified: hold` y `degrade_to: step`, publicada desde la ficha.
- **Cierre.** Fila D36 fuera de `docs/arquitectura.md` §7, spec
  `implementada`, índice y §6 al día. `make ci` en verde.

## Riesgos

- **Coste.** El verificador gasta de un tope nuevo de 800 000 tokens que no
  existía. La spec lo acepta y lo revisa con las primeras reviews reales.
- **`hold` con tope corto esconde.** Con `verifier_max_findings` en 5 (el
  valor de fábrica) y P2 en el umbral, todo lo que pase del quinto queda sin
  publicar. Este despliegue tiene el tope en 20; quien adopte `hold` con el
  de fábrica lo verá en el recuento de la 071. El ADR lo dice.
- **La carrera de la comprobación previa.** Ver las decisiones: la cubre el
  turno final forzado de siempre, con un motivo distinto del de la decisión 2.
- **`step` cambia lo publicado a quien restaure valores.** Un P1 sin
  verificar sale como P2, no como P3. Es la decisión de la spec.
