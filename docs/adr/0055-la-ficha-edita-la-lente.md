# ADR-0055 — En las personas, la ficha edita la lente y la lente viaja

- **Estado:** Sustituido por [ADR-0063](0063-la-hoja-por-capas.md)
- **Fecha:** 2026-12-06

## Contexto

Desde [ADR-0050](0050-la-ficha-edita-la-persona.md), la ficha de cada rol
edita un documento, `persona`, que el modelo no recibe. En las diecisiete
personas del fan-out ese documento era el markdown de la skill
`ce-code-review`, y el enfoque que de verdad le llegaba al modelo era otro
texto: el párrafo de lente que la migración `0009` había puesto al principio de
`instructions`. Editar la ficha no cambiaba la review. Además, aquella lente
empezaba mandando devolver `{"findings": []}` si el cambio no era del área del
rol, antes de leer nada. Lo cuenta
[048](../iniciativas/archivo/048-lente-sobre-el-cambio-entero/spec.md) (D1 y D5).

## Decisión

1. Cada persona del fan-out tiene en `node_prompts` tres claves: `system`,
   `lens` e `instructions`. La clave `persona` sale de ellas y publicarla en
   una persona responde `400`. `lens` no puede estar vacía y tiene un tope de
   12 000 caracteres (`MAX_LENS_CHARS`).
2. El sistema que recibe el modelo es `system`, una línea en blanco y `lens`.
   Si el rol usa el bucle de lectura, el protocolo de herramientas va detrás.
   `instructions` es solo el contrato JSON (`REVIEWER_INSTRUCTIONS`).
3. La fábrica de la lente está en `reviewer_prompts`. «Restaurar valores» la
   copia y deja `system` e `instructions` como estaban publicados. La lente
   dice qué hallazgo emitir y cuál callar. Si la persona entra en la review lo
   decide la puerta de `scope` (048 D2), no la lente.
4. El markdown de la skill no se envía con el motor `llm`. La ayuda del nodo
   en el escritorio lo enseña de solo lectura. `arch` no tiene markdown en la
   skill, y `src/agent_review/personas/arch.md` desaparece.
5. La migración `0015` convierte cada persona. Si `instructions` termina con
   el contrato de fábrica, lo que va delante pasa a `lens` e `instructions` se
   queda con el contrato. La lente de fábrica de `0009` se cambia por la nueva,
   sin la salida anticipada. Si `instructions` no termina con el contrato,
   `lens` toma la fábrica, `instructions` se conserva y la migración lo
   registra. Una `persona` editada no se convierte en lente: nunca se envió y
   queda en el historial. La misma regla (`upgrade_persona_body`) sirve para un
   documento viejo que llegue después, por ejemplo uno restaurado del
   historial.
6. El verificador, el corrector y `cli` siguen como dice ADR-0050: su ficha
   edita `persona`, el modelo no la recibe y su fábrica está en
   `src/agent_review/personas/`.

## Consecuencias

- Editar la lente cambia la siguiente review y el fingerprint de cualquier
  grabación de esa persona ([ADR-0017](0017-replay-determinista-con-fingerprint.md)).
  Con la lente de fábrica nueva cambian todas las grabaciones de personas.
- La imagen anterior no entiende `lens` y la nueva rechaza `persona` en una
  persona. Antes de que la nueva aplique `0015`, el `web` y el `worker` de la
  anterior tienen que estar parados, como pasó con `0011`. Un escritorio
  anterior, que reenvía `persona`, recibe `400`, así que se publica con este
  corte.
- Un documento sin `lens` (anterior a `0015`) no rompe la carga. El lector lo
  convierte con la regla de `0015` y sigue.
- Las lentes de fábrica caben en el sistema de cada turno. Ninguna llega al
  tope.

## Alternativas descartadas

- **Convertir en lente el markdown de la skill sembrado por `0011`.** Mandaría
  desde el primer día hasta 19 000 caracteres (`learnings-researcher.md`) en
  cada turno de cada persona. Además, ese markdown está escrito para el
  orquestador de la skill, no para un revisor que ya recibe un diff.
- **Dejar la lente en `instructions` y que la ficha la edite ahí.** El mensaje
  de usuario mezclaría el enfoque con el contrato JSON. Validar el contrato
  obligaría a separar las dos partes en cada publicación.
- **La lente delante del `system`.** El rol tiene que presentarse antes de
  decir lo que caza.
