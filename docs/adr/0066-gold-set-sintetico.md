# ADR-0066 — El gold set es sintético y no congela una medida

- **Estado:** Aceptado
- **Fecha:** 2026-12-08
- **Enmienda:** 2026-12-12. La lista de dificultades gana `ajeno` en [ADR-0069](0069-el-fichero-que-el-diff-no-toca.md). El punto 4 quedó atrás el 2026-12-08: los cinco casos de esa medida sí tienen `recorded.json`. `l-nomina` no.

## Contexto

El único caso medible era `tests/eval/pr_3/`: un diff viejo de este mismo
repositorio, etiquetado a partir de lo que un modelo publicó en su día. La
grabación ya no casaba con el prompt ([042](../iniciativas/archivo/042-revision-en-profundidad/plan.md))
y el test de CI solo comprobaba que el *replay* abortaba. Un número de recall
sobre ese caso no decía si el revisor encuentra un fallo obvio, uno que exige
otro fichero, o si se inventa un fallo donde el código es correcto.

[ADR-0017](0017-replay-determinista-con-fingerprint.md) sigue valiendo para
cuando haya una grabación: un prompt distinto aborta. [ADR-0025](0025-matcher-del-gold-set-mide-el-defecto.md)
sigue valiendo para atribuir un hallazgo a una etiqueta. Ninguno de los dos
elige el corpus.

## Decisión

1. El corpus vive en `tests/eval/gold/`. Cada caso es código escrito para la
   medida, con `fixtures/base`, `fixtures/head` y un `diff.patch` generado por
   `difflib` (no por git). El `head_sha` es la cadena `head`.
2. La etiqueta lleva `difficulty`: `obvio` (la contradicción cabe en el hunk),
   `local` (el otro dato está en el mismo fichero, a más de 3 líneas), `cruce`
   (está en otro fichero que también entra en el diff) o `sutil` (la línea
   parece normal). El caso lleva `size`: `S` (1 fichero, menos de 40 líneas de
   diff), `M` (4 a 6 ficheros, 60 a 120 líneas) o `L` (12 ficheros o más, al
   menos 250 líneas).
3. `must_not_report` es una trampa: el comportamiento del `head` es el correcto
   y el diff lo hace parecer un fallo. `acceptable` es un apunte cierto y de
   poco valor. Lo que un modelo invente y no esté etiquetado sigue siendo
   `fp_unknown` hasta que una persona lo juzgue.
4. No se versiona `recorded.json` ni `expected_report.json`. `make eval` sin
   grabación imprime el oráculo y sale 0. CI comprueba anclas, bandas,
   dificultades y el comportamiento plantado. No afirma un recall.
5. Se borra `tests/eval/pr_3/` y su test de regresión. La 006 queda como
   historia del harness, no como corpus.

## Consecuencias

- Hasta la primera grabación no hay recall que comparar. Una iniciativa que
  diga «el recall no baja» tiene que grabar antes, sobre este corpus.
- `local` y `cruce` no se pueden ver solo con el hunk. La corrida que pretende
  medirlos lleva herramientas (`TOOLS=1`).
- El matcher no parte el informe por dificultad. La etiqueta guarda el dato
  para cuando se mida; el recall global sigue siendo el de [ADR-0025](0025-matcher-del-gold-set-mide-el-defecto.md).

## Alternativas descartadas

- **Seguir con el PR #3 y añadir casos al lado.** El caso viejo medía una
  review de este repo y su grabación ya no reproducía. Mezclarlo con casos
  nuevos deja dos listas de verdad.
- **Congelar un baseline el mismo día del corpus.** Sería la primera corrida
  de un modelo, no un oráculo. El oráculo son las etiquetas.
- **Generar el diff con git.** El hash abreviado y el formato del encabezado
  cambian con la versión de git. `difflib` deja el `diff.patch` estable.
