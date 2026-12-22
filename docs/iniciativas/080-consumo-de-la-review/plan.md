Última modificación: 2026-12-22 | Creado: 2026-12-22

# Plan — La review gasta menos (080)

> Plan de la [spec](spec.md), aprobada el 2026-12-22. Diecinueve tareas en cinco
> bloques. Las tareas están en el [todo](todo.md).

## Overview

Tres cambios independientes en el código y una medida al final:

- **Bloque A, la hoja común.** `assemble_prompt` reordena las capas: el sistema
  deja de empezar por la guía y el mensaje de usuario acaba con ella. Es el cambio
  que más ahorra y el único con riesgo de calidad. Por eso lleva su propio
  checkpoint con una review real del PR 107 antes de seguir.
- **Bloque B, la hoja más corta.** Parches anclados nuevos en `diff-scope.md` y en
  `<output-contract>`. Ahorra poco y no depende de A, pero los dos cambian la
  huella del prompt: el gold set se regraba una sola vez, después de A y B.
- **Bloque C, el gold set.** Regrabar con el motor `llm` y comparar con la
  grabación de la 059.
- **Bloque D, `verify` en paralelo.** El verificador pasa a admitir ramas a la
  vez (instancia por candidato, saldo retenido, contexto de la traza) y el nodo
  lanza hasta `verifier_max_concurrent` candidatos. No cambia ningún prompt.
- **Bloque E, la medida y el cierre.** Dos relanzamientos del PR 107, la medida
  de `verify` con los 20 candidatos de partida y los documentos.

## Decisiones de implementación

1. **Seis capas, otro orden.** `assemble_prompt` devuelve `normas`, `contrato`,
   `protocolo` (sistema) y `contexto`, `material`, `guia` (usuario). La capa
   `guia` es `Reviewer name: <rol>`, una línea en blanco y `<persona>…</persona>`.
   Sigue siendo la única de dueño `dial`. El cuaderno se queda en `material`
   (enmienda de la spec del 2026-12-22). `render` no cambia: concatena por canal en
   el orden de la tupla.
2. **`Reviewer name` sale con un tramo de una línea.** Se añade a `_PATCHES` como
   `A7`, de `Reviewer name: {reviewer_name}` hasta el salto de línea que lo sigue,
   sustituido por nada. `_span` exige hoy que el fin aparezca una sola vez en todo
   el texto, y un salto de línea no lo cumple. `A7` usa una forma nueva: un tramo
   literal completo, `("A7", "Reviewer name: {reviewer_name}\n", None)`, que se
   exige una sola vez y se quita entero.
3. **Los parches de `diff-scope.md` son una tabla aparte.** `_SCOPE_PATCHES`
   (`S1` «Scope Discovery», `S2` «Remote scope», `S3` la última frase de «Evidence
   Tools») se aplican al texto del fichero antes de sustituir
   `{diff_scope_rules}`. `validate_manifest` los comprueba sobre `diff-scope.md`.
   Los sustitutos son vacíos, y se colapsan las líneas en blanco que queden.
4. **Los de `<output-contract>` van en `_PATCHES`** como `A8` a `A12`, con
   sustituto vacío: «Synthesis suppresses…», «You are a leaf reviewer…», la regla
   de `action-class-rubric.md`, la frase de `pr-remote` en «Line provenance» y la
   de «PR-comment output». Cada uno, anclado de la frase de inicio a la de fin.
5. **El verificador se bifurca por candidato.** `LlmVerifier.fork()` devuelve una
   instancia con el mismo modelo, lector, límites, presupuesto y textos, y sus
   propios `last_*`. El nodo usa una bifurcación por candidato cuando el
   verificador la ofrece y el dial es mayor que 1. Sin `fork` (los dobles de los
   tests, otros puertos), el nodo va en serie, como hoy.
6. **La comprobación de saldo se queda retenida.** `run_tool_loop` acepta
   `prepaid: int = 0`, una reserva ya hecha por quien llama. En el primer turno,
   si `prepaid > 0`, no reserva y usa `held_tokens = prepaid`. El verificador ya no
   suelta la estimación: se la pasa al bucle. La estimación usa el mismo `system`
   efectivo y el mismo prompt que el primer turno, así que la cantidad casa. Si
   algo falla entre la comprobación y el bucle, se devuelve.
7. **El nodo `verify` reparte con un `ThreadPoolExecutor`** de
   `verifier_max_concurrent` hilos. Cada candidato se envía con
   `contextvars.copy_context().run`, así que hereda la traza y el dial de LangSmith
   del nodo. Los resultados se guardan por `finding_id` y `stamped` se arma
   después, recorriendo `merged` en su orden. Las sumas (`spent`, `cached`,
   `reads`) se hacen al final, en el orden de los candidatos.
8. **Un error transitorio para el reparto.** Al primer transitorio no se envían
   más candidatos. Se espera a los que están en curso y se relanza el primero, en
   el orden de los candidatos. Un error permanente sigue dejando `unproven` (V5).
9. **El dial** `verifier_max_concurrent: int = 3`, sección del verificador, mayor
   o igual que 1. Con 1, el nodo va en serie y no crea hilos. *Enmienda del
   2026-12-22:* lleva migración (`0026`, `verificador_en_paralelo`), porque un test
   exige que la siembra cubra el catálogo entero.
10. **La medida de `verify`** es un script, `scripts/medir_verify.py`. Lee del
    checkpoint de Postgres el estado de la review de partida (`thread_id` del PR 107
    de la traza), vacía `verifications` y corre el nodo `verify` dos veces, con el
    dial a 1 y a 3. Imprime, por corrida: pared, tokens, caché y veredictos.
    Necesita la pila levantada (`make up`) y llama al modelo.

## Orden y dependencias

```mermaid
flowchart LR
  A[A · hoja común] --> CPA{Checkpoint A<br/>review del PR 107}
  CPA --> B[B · hoja más corta]
  B --> C[C · gold set regrabado]
  D[D · verify en paralelo] --> E[E · medida y cierre]
  C --> E
```

- A y D no comparten ficheros (salvo los documentos) y se pueden hacer en
  cualquier orden. A va primero porque su checkpoint puede revertirlo.
- B espera al checkpoint A: si A se revierte, B sigue igual, pero el gold set se
  regraba una sola vez.
- C espera a A y B. E, a todo.

*Enmienda del 2026-12-22, al implementar:* B se hizo justo después de A, sin
esperar al checkpoint A. Así el gold set se regraba una sola vez, y la review
real del PR 107 (GM5) mide A y B juntos. B apenas mueve la entrada sin caché:
su texto va en el sistema, que ya se cachea. Hasta GM10, los dos tests que
reproducen la grabación (`test_eval_banco`, `test_eval_goldset`) fallan por la
huella, y `make ci` no está verde.

## Checkpoints

- **A.** `make ci` verde. Un test fija que dos personas producen el mismo sistema y
  el mismo mensaje de usuario hasta la capa `guia`. Una review real del PR 107 en
  `2b0ecb4` baja la entrada sin caché de `reviewer` frente a la traza de partida.
  Si no baja, se revierte el bloque A antes de seguir (riesgo de la spec).
- **B.** `make ci` verde. Ningún tramo de la decisión 2 en el sistema;
  `validate_manifest` falla si un ancla desaparece o se duplica.
- **C.** El gold set regrabado no baja el recall ni sube los descartes frente a la
  059.
- **D.** `make ci` verde. Tests de orden, sumas, contexto de la traza, transitorio y
  saldo.
- **E.** Los criterios de hecho de la spec, comprobados en LangSmith y con
  `scripts/medir_verify.py`.

### Medida del gold set, 2026-12-22 (GM10)

Rol `correctness`, sin herramientas, los seis casos que ya tenían grabación
(`l-nomina` sigue sin ella). Las dos columnas usan las mismas etiquetas: las de
esta rama, aplicadas también a la grabación anterior.

| | Grabación anterior (2026-12-12) | Regrabación (080) |
|---|---|---|
| Aciertos (`tp`) | 12 de 16 | 15 de 16 |
| Trampas publicadas (`fp_labeled`) | 4 | 9 |
| Sin etiqueta (`fp_unknown`) | 3 | 2 |
| Descartes por contrato y por L0 | 0 | 0 |
| Tokens de prompt / de salida | 102 667 / 57 401 | 96 475 / 12 555 |

El recall no baja y los descartes no suben: el criterio de la spec se cumple.
Las trampas publicadas suben de 4 a 9. La comparación no aísla el prompt: la
grabación anterior se hizo con `deepseek-v4-flash-revisor` (razonamiento
`medium`) y la de fábrica de hoy es `deepseek-v4-flash` sin razonamiento (0
tokens de razonamiento frente a unos 45 000).

Etiquetas nuevas, juzgadas contra el `head`:

- `iva-sin-escala` (m-pedido) casa también «divide por 100».
- `despensa-sin-validar` (l-despensa) casa también «comprobar»; `ajuste-cero`
  (l-inventario), «delta 0». Son esas trampas con otras palabras.
- Trampa nueva `franquicia-solo-local` (m-pedido): otra zona pasa por `tarifa`,
  que valida la zona.
- Quedan dos `fp_unknown` en l-despensa: `caducados` ignora `hoy` (cierto, sin
  llamador) y la retirada parcial de `cerrar` (cierta, ya en `base`). Serían
  `acceptable`, pero caen a 3 y 5 líneas de dos trampas, y el oráculo exige más
  de 5 entre etiquetas del mismo fichero.

### Medida de `verify`, 2026-12-22 (GM18, primera parte)

`scripts/medir_verify.py` sobre el hilo de partida
(`pcgarat/agent-review-langgraph:107:2b0ecb4…:panel`), los mismos 20 candidatos
(6 más quedan fuera del tope), con el verificador de fábrica
(`deepseek-v4-flash-revisor`, razonamiento `medium`).

| | Traza de partida | Hoy, en serie (1) | Hoy, en paralelo (3) |
|---|---|---|---|
| Pared | 7 min 9 s | 8 min 13 s | 2 min 46 s |
| Tokens | 0,71 M | 0,81 M | 0,80 M |
| Caché | 0,32 M | 0,33 M | 0,47 M |
| Turnos / lecturas | — | 62 / 133 | 61 / 137 |
| Veredictos | 16 `unproven`, 4 `refuted` | 13 `unproven`, 7 `refuted` | 11 `unproven`, 8 `refuted`, 1 `confirmed` |

La pared en paralelo es el 39 % de la de partida: cumple el criterio
(≤ 3 min 35 s). Frente a la serie del mismo día, los tokens bajan un 0,8 %. Frente a
la traza suben un 13 %, pero la serie de hoy sube lo mismo (14 %): la diferencia
es del modelo entre corridas, no del paralelo. La caché sube con el paralelo (de
0,33 M a 0,47 M). Los veredictos cambian entre corridas, también en serie.

`make eval RECORD=1` necesita `LLM_API_KEY` en el entorno. En esta máquina la
clave está en `data/stack.env` y no en `.env`; la corrida se lanzó con la
variable en la orden.

## Riesgos

- **La caché del proveedor no acompaña.** El checkpoint A lo detecta con una
  review real antes de invertir en lo demás.
- **Saldo retenido.** Con ramas a la vez, cada comprobación retiene
  `estimación + max_tokens` del verificador (hasta 65 536 de salida). Con un
  `verifier_budget_tokens` justo, la tercera rama puede quedarse sin saldo donde en
  serie habría pasado. Es contabilidad correcta, pero cambia veredictos; los tests
  de D lo fijan y la medida de E lo cuenta.
- **El checkpoint de partida.** `scripts/medir_verify.py` depende de que el hilo
  de la review del 2026-12-21 siga en Postgres. Si se borró, la medida de
  `verify` se hace con los candidatos del primer relanzamiento, en serie y en
  paralelo, y se anota en la spec.
- **Fingerprint.** A y B rompen todas las grabaciones a la vez; C las rehace en el
  mismo PR que B.

## Documentos que cambian

| Bloque | Documento |
|---|---|
| A | ADR-0076 nuevo; ADR-0065 `Sustituido por ADR-0076`; `docs/adr/README.md`; `CONTEXT.md` («Capa del prompt»); `arquitectura.md` (las capas); `operacion.md` §5 (la vista de la ficha) |
| B | ADR-0076 (los tramos); `desarrollo.md` §3 si cambia cómo se añade un parche |
| D | `operacion.md` §2 (dial); `arquitectura.md` §3 (nodo `verify`); `desarrollo.md` §2 y §4 (tests e invariante del orden) |
| E | `operacion.md` §1 (`scripts/medir_verify.py`); spec `implementada`; índice; `arquitectura.md` §6 |
