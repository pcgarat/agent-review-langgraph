# ADR-0089 — El tope del verificador cuenta sitios y un confirmado mal escrito se publica

- **Estado:** Aceptado
- **Fecha:** 2026-12-31

Extiende el [ADR-0074](0074-el-gate-deja-en-hold-lo-que-no-se-pudo-verificar.md). Sale del
corte A de la [096](../iniciativas/archivo/096-un-veredicto-por-sitio/spec.md).

## Contexto

Desde el [ADR-0088](0088-la-fabrica-verifica-p2-y-retiene.md) lo que el verificador no
confirma no se publica. Eso convierte en pérdidas dos cosas que antes solo eran ruido:

- El tope de 20 contaba hallazgos. El mismo defecto visto por cuatro personas gastaba
  cuatro, y lo que quedaba fuera se escondía sin que nadie lo mirara.
- Un `confirmed` sin escenario de tres partes baja a `unproven`. De 20 hallazgos `P0`–`P2`
  en ese caso, 17 eran reales; uno, un P0 de seguridad que no veía nadie.

## Decisión

- `verifier_max_findings` cuenta **sitios**: los candidatos del mismo fichero con anclas a
  cinco líneas o menos (`ranking.blocks`). Un sitio entra con todos sus candidatos, por el
  orden de su mejor candidato.
- `_adjudicate` marca `confirmed_without_scenario` en el veredicto cuando las citas están
  servidas y solo falta el escenario. Con `hold`, ese hallazgo se publica degradado. La
  marca la pone el código; la política no lee la prosa del modelo.
- Una cita no servida se sigue reteniendo: falta la prueba. De 14 casos, 3 eran reales.

## Consecuencias

- En los siete casos vuelve el P0 perdido (24 defectos de 24) y los falsos publicados
  pasan de 4 a 10. Con la fábrica anterior al ADR-0088 eran 32.
- Tres de esos falsos los confirma el verificador. Antes los tapaba el tope por
  casualidad; ahora se ven y se pueden afinar.
- Un sitio con varios hallazgos cuesta más. Lo acota `verifier_budget_tokens`; lo que se
  queda sin saldo se publica degradado. Con el
  [ADR-0090](0090-un-veredicto-por-defecto.md), cada sitio es una sola verificación.
- El nombre del dial no cambia, para no migrar lo publicado.

## Alternativas descartadas

- **Subir el tope.** Más llamadas sin resolver qué se queda fuera.
- **Verificar solo la cabeza de cada sitio.** Un sitio puede tener dos defectos.
- **Publicar el confirmado sin escenario con su severidad.** El contrato pide el
  escenario para fiarse de un P0 o un P1.
- **Pedir el escenario otra vez al modelo.** Gasta otro turno. Si el corte B no lo mejora,
  se mide aparte.
