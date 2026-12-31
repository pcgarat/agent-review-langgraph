# ADR-0097 — Un fallo dice quién da la entrada que lo provoca

- **Estado:** Aceptado
- **Fecha:** 2026-12-31

Amplía el [ADR-0091](0091-verdad-y-consecuencia.md) y precisa el
[ADR-0088](0088-la-fabrica-verifica-p2-y-retiene.md) y el
[ADR-0090](0090-un-veredicto-por-defecto.md). Sale de la
[099](../iniciativas/099-profundidad-y-verificador/spec.md).

## Contexto

De los falsos que se publicaban en el gold set, la mayoría eran `confirmed` cuyo motivo decía a la
vez «sin llamadores» o «incidencia no medida». El hecho era cierto; la entrada que lo provocaba se
la inventaba el verificador. Los demás eran `P3`, que se publicaban sin que nadie los mirara.

Había además defectos reales que bajaban un escalón solo porque el escenario venía sin flechas, y
hallazgos que la respuesta no nombraba y salían publicados sin veredicto.

## Decisión

- **Un `failure` lleva `trigger`:** `code` (un llamador leído), `contract` (un uso normal de lo que
  el código ofrece), `outside` (llega de fuera sin validar) o `assumed` (lo supone el verificador).
- **`assumed` no llega al PR.** El nodo cambia su `impact` a `unreached`, que baja a `P3` y se queda
  en la ficha por `gate:impact`. El modelo no puede escribir `unreached`: lo pone el código.
- **Lo grave no se toca.** Un `P0` o un tema protegido se publica igual, como en el ADR-0091.
- **Ante la duda, se publica.** Si falta `trigger`, se pide una vez. Si insiste, cuenta como fallo.
- **El umbral de fábrica llega a `P3`.** Un `P3` que no se confirma se retiene como los demás.
- **Todas las pegas van en una vuelta y cada una una vez:** ids, `impact`, `trigger`, escenario y
  citas. Cada vuelta gasta uno de los pocos turnos.
- **Lo que la respuesta deja suelto se pregunta aparte,** una vez, en otra llamada solo con eso.
  Si no juzgó ninguno, el sitio era demasiado para una llamada y se pregunta en dos mitades. Si esa
  llamada falla, lo ya juzgado se conserva.
- **Los sitios se juzgan por gravedad.** Con los `P3` dentro, el presupuesto se podía acabar antes
  de llegar a un `P1`.
- **Un defecto cierto mal contado se confirma con su título corregido.** El verificador escribe el
  `title` y el nodo lo pone en el hallazgo, con su motivo y sin el arreglo que proponía el revisor,
  que defendía el título viejo. No puede servir para otro fallo. Un título que ya lleva otro
  hallazgo de la misma línea no se pone.
- **La migración `0043`** añade los campos a la guía publicada y sube el umbral solo si guarda el
  valor que puso la `0035`. No distingue ese valor del mismo elegido por una persona.

## Consecuencias

- El verificador juzga más sitios y gasta más. Las cifras están en el
  [plan de la 099](../iniciativas/099-profundidad-y-verificador/plan.md).
- Un fallo real en una función que todavía no llama nadie se puede quedar en la ficha si el
  verificador lo clasifica como `assumed`. Para eso existe `contract`.
- Las grabaciones del gold set caducan y hay que rehacerlas.
- El examen del gold set puntúa con el título y el motivo del revisor, que es sobre lo que se
  escribieron las etiquetas.

## Alternativas descartadas

- **Pedirlo solo en la guía.** Ya decía que refutara lo que no se sostiene, y aun así confirmaba.
  Un campo cerrado obliga a contestar y lo puede aplicar el código.
- **Publicarlo un escalón por debajo.** Sigue siendo un comentario falso que alguien tiene que leer.
- **Rechazar todo lo que no tenga llamador en el repo.** Escondería fallos de funciones nuevas y de
  bibliotecas.
