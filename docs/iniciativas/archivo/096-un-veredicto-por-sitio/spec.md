Última modificación: 2026-12-31 | Creado: 2026-12-31

# Un sitio del código, un veredicto

> **Estado:** implementada (2026-12-31)
>
> **Implementada:** 2026-12-31, en el PR #157. El reparto en sitios, la fusión y el tope viven en
> `graph/build.py`; el agrupador, en `adapters/llm_grouper.py`; el contrato, en
> `adapters/llm_verifier.py` y las migraciones `0035`, `0036` y `0038`.

## Objetivo

Que el mismo defecto, visto por varias personas, sea un solo hallazgo: que gaste una
verificación, reciba un veredicto y salga una vez. Y que un defecto que el verificador
confirma no desaparezca por el formato de su respuesta.

### Qué falla hoy

El merge solo une títulos idénticos
([ADR-0014](../../../adr/0014-criterio-de-merge-entre-personas.md)). Cada persona redacta el
suyo, así que casi nunca coinciden. En `m-pedido`, `precio.py:8` tiene cuatro:

- «El IVA no divide entre 100»
- «iva devuelve el porcentaje sin dividir entre 100»
- «iva() devuelve el porcentaje sin dividir entre 100»
- «IVA sin dividir por 100 multiplica el importe por el tipo»

Medido el 2026-12-31 en *replay* sobre los siete casos:

| Qué | Cifra |
|---|---|
| Hallazgos antes y después del merge (`grafo`) | 130 → 121 |
| … de ellos, repiten un defecto ya encontrado | 41 |
| … sitios distintos (`ranking.blocks`) | 50 |
| Candidatos `P0`/`P1` de `l-inventario` (`completa`), con un tope de 20 | 21, en 5 sitios |
| Candidatos `P0`–`P2` de `l-inventario`, con el mismo tope | 35 |

Tres daños:

1. **El tope se gasta en repetidos.** Desde el
   [ADR-0088](../../../adr/0088-la-fabrica-verifica-p2-y-retiene.md) lo que queda fuera del
   tope no se publica: un defecto real puede desaparecer porque otro se verificó cuatro
   veces.
2. **Veredictos que se contradicen.** `transferencia-no-rastreada`, en
   `transferencia.py:30`, sale dos veces `confirmed`, una `refuted` y una `unproven`.
3. **Confirmado y escondido.** Si el verificador dice `confirmed` y el escenario no trae
   tres partes, `_adjudicate` lo baja a `unproven` y `hold` lo esconde. De 20 hallazgos
   `P0`–`P2` en ese caso, 17 eran reales. Uno es `token-en-bitacora`, un P0 que se pierde
   entero. *(Corregido el 2026-12-31: decía 5 de 6, contados sobre motivos recortados.)*

El comentario del PR ya agrupa por cercanía (071), así que ahí la repetición apenas se
ve. Se ve en la ficha, en el gasto y en lo que el tope deja fuera.

## No-objetivos

- Que las personas propongan menos falsos. Es trabajo de sus guías, con la
  [088](../088-evaluador-que-afina-el-grafo/spec.md).
- Parecido de texto o un nodo nuevo con modelo para fundir. Los descartaron el ADR-0014,
  el [ADR-0077](../../../adr/0077-el-resumen-publica-un-cupo.md) y la retirada de la 072.
- Cambiar el cupo del comentario ni la atribución del gold set.

## Decisiones

Aprobadas con la spec el 2026-12-31.

- **D1. El grupo es el sitio.** Mismo fichero y anclas a cinco líneas o menos:
  `ranking.blocks`, la regla que ya usan el orden del verificador y el cupo.
- **D2. El tope cuenta sitios.** `verifier_max_findings` pasa a contar grupos. Un grupo
  entra con todos sus candidatos, en el orden de `rank_key` de su cabeza.
- **D3. Una llamada por sitio, un veredicto por defecto.** El verificador recibe todos los
  hallazgos del grupo, lee una vez y dice cuáles describen el mismo defecto y qué
  veredicto tiene cada defecto. Decide él porque es quien lee el código.
- **D4. No se funde solo por cercanía.** En las grabaciones hay sitios con dos defectos
  reales distintos: 1 de 50 en `grafo` y 2 de 43 en `completa`. Fundir a ciegas taparía
  uno.
- **D5. Se funde después de verificar.** Los hallazgos de un mismo defecto pasan a ser uno
  en `merged`, con las reglas del ADR-0014 para el representante: la evidencia más rica,
  la severidad más grave y el tema protegido. Los demás quedan en `merge_dropped`.
- **D6. Ante la duda, separados.** Un hallazgo que la respuesta no nombra, o nombra dos
  veces, no se funde y queda `unproven`. Con `hold` se publica un escalón abajo: nadie lo ha
  juzgado (enmienda del 2026-12-31, revisión de la rama). Los *grounded* y los que no son candidatos no
  se funden.
- **D7. Un `confirmed` mal escrito no se esconde.** Si solo falla el escenario de tres
  partes, el hallazgo sigue `unproven`, pero se publica un escalón abajo, como el que no
  se pudo leer. Una cita no servida se sigue reteniendo: ahí falta la prueba, y de los 14
  casos medidos solo 3 eran reales.

## Diseño o contrato

Entrada del verificador: `findings`, una lista con los campos que hoy lleva `finding`, más
el *hunk* del fichero y las lecturas unidas del grupo. Salida:

```json
{
  "defects": [
    {
      "ids": ["correctness-3", "arch-1"],
      "verdict": "confirmed|refuted|unproven",
      "failure_scenario": "entrada/estado -> file:line -> resultado",
      "evidence": ["file:line cita textual"],
      "reason": "breve"
    }
  ]
}
```

`_adjudicate` y `_downgrade_protected` se aplican a cada defecto. `verifications` sigue
indexado por hallazgo, con el veredicto de su defecto, para que un reintento, la ficha y
el barrido lo lean igual. Un grupo de un solo hallazgo usa el mismo contrato.

Dos cortes, cada uno con su PR:

| Corte | Qué lleva | Cambia lo que se pregunta al modelo |
|---|---|---|
| A | D1, D2 y D7 | No, pero sí qué hallazgos se verifican |
| B | D3, D5 y D6 | Sí: contrato del verificador |

Toca `graph/build.py` (`_verification_candidates`, `verify`, `_adjudicate`),
`adapters/llm_verifier.py`, `ports/verifier.py`, `node_prompts.py`, `domain/models.py`
(`could_not_read`), el barrido y el examen, que adjuntan veredictos por grupo de merge, y
un ADR que matiza el 0014.

## Riesgos

- **El verificador junta dos defectos distintos.** Taparía uno. Se mide: ningún caso puede
  perder un defecto que hoy está en `merged`.
- **Un veredicto equivocado pesa más.** Hoy un `refuted` erróneo lo compensan las copias.
  Con uno por defecto, no hay segunda opinión.
- **Más trabajo por llamada.** Un sitio con cinco hallazgos puede agotar los turnos del
  verificador. El corte A no tiene este riesgo.
- **Regrabar dos veces.** El ADR-0088 ya invalidó cinco grabaciones y cada corte cambia
  las llamadas. Conviene regrabar una vez, al cerrar el B. *(Corregido el 2026-12-31: el B
  cambia el prompt del verificador, así que invalida las catorce, `grafo` y `completa`, y
  hasta regrabar no hay barrido ni examen.)*

- **D7 puede depender del modelo.** En el gold set, 17 de los 20 confirmados sin escenario
  completo eran reales. En el PR 107, con `glm5.3-flash` y dos pasadas sobre los mismos 34
  hallazgos, lo eran 3 de 11; por la cita, 1 de 6. Son pocos casos y otra sesión hizo la
  medida. Si al regrabar con ese verificador se repite, D7 publica sobre todo falsos y hay
  que volver a decidirla.

## Medida del corte A

Barrido del 2026-12-31 sobre las grabaciones completas, con los 24 defectos de los siete
casos. «Falsos» son los publicados.

| Política | Encontrados | Falsos |
|---|---|---|
| Fábrica anterior al ADR-0088 | 24 | 32 |
| ADR-0088 | 23 (falta un P0) | 4 |
| ADR-0088 y corte A | 24 | 10 |

De los seis falsos que vuelven, tres salen porque ahora el verificador los mira y los
confirma: antes los escondía el tope, no un juicio. Los otros tres son confirmados sin
escenario completo (D7).

## Medida del corte B

Simulada el 2026-12-31 sobre las grabaciones completas, sin llamar al modelo. Los
veredictos son los grabados y junta los hallazgos que casan la misma etiqueta del gold
set. Es **el mejor caso** de la fusión, no lo que hará el modelo; eso lo dirá la
regrabación.

| Qué | Sin fundir | Fundiendo |
|---|---|---|
| Verificaciones de los siete casos | 125 | 42 |
| Repetidos publicados | 55 | 3 |
| Defectos encontrados en lo publicado | 24 | 24 |

`l-despensa` tiene un sitio con 15 hallazgos: es donde el verificador puede quedarse sin
turnos o juntar de más.

## Medida final

Las catorce grabaciones del 2026-12-31, con la cadena entera: cortes A y B, agrupador, `impact`
de la 097 y los modelos baratos. Son 24 defectos en siete casos, y costaron 21,3 créditos.
«Falsos» y «repetidos» son los publicados.

| Grabación | Encontrados | Falsos | Trampas | Repetidos | Hallazgos publicados |
|---|---|---|---|---|---|
| `grafo` de antes (`main`, ADR-0087) | 21 | 33 | 11 | 27 | 82 |
| `grafo` nueva | 22 | 13 | 6 | 0 | 38 |
| `completa` nueva | 24 | 9 | 5 | 0 | 35 |

- **De los 2 que faltan en `grafo`, uno no lo propuso nadie** (`tramo-incluye-el-techo`): es la
  variación de las personas.
- **El otro lo refutó el verificador** (`transferencia-no-rastreada`). El fallo se nota en
  `transferencia.py` y su causa está en `politica.py`, que el mismo cambio toca. El verificador
  leyó los dos, pero no recibe el *hunk* del segundo, y dio el comportamiento por intencionado y
  anterior. El defecto llega al PR por el hallazgo de `politica.py`, que confirmó como fallo; la
  etiqueta pide el otro sitio. En `completa` también lo juzga mal en ese sitio. Lo arregla la
  enmienda de la [097](../097-verdad-y-pertinencia/spec.md), que regrabó las catorce y trae la
  medida nueva.
- **D7 se queda.** De 19 confirmados sin escenario completo, 18 son defectos reales. El temor de
  que con `glm5.3-flash` fueran casi todos falsos no se cumple aquí.
- **`impact` no esconde ninguno de los 24.**

**Al cerrar**, con las catorce que regrabó la enmienda de la 097:

- Ningún sitio queda fuera del tope: el caso mayor tiene 11.
- `m-pedido` deja un hallazgo por defecto y `token-en-bitacora` se publica en las dos grabaciones.
- De 19 confirmados sin escenario completo, 14 son defectos etiquetados: la D7 se queda.
- **Fundir cambia lo que casa con las etiquetas.** El hallazgo que queda puede contar el defecto
  con otras palabras, y pasó con `embargo-sin-exceso`. Antes de dar un defecto por perdido hay que
  mirar los fundidos con él.

## Enmienda: un agrupador para los repetidos lejanos

> Propuesta y aprobada por Paco el 2026-12-31. La decisión está en el
> [ADR-0092](../../../adr/0092-un-agrupador-junto-a-la-cercania.md).

La cercanía no ve un repetido que está a más de cinco líneas o en otro fichero. Un modelo
que solo lee los hallazgos sí. Lo midió otra sesión, contando parejas:

| Muestra | Cercanía: junta / mezcla | Agrupador, dos pasadas unidas: junta / mezcla |
|---|---|---|
| PR 107, 34 hallazgos | 2 de 5 / 25 | 5 de 5 / 0 en tres uniones; 3 de 5 / 0 en otra |
| PR 151, 30 hallazgos | 1 de 1 / 48 | 1 de 1 / 0 en dos uniones; 1 de 1 / 1 en otras dos |
| Gold set, 130 hallazgos | 163 de 163 / 44 | 163 de 163 / 0 |

Pero no puede sustituir a la cercanía, porque el tope cuenta grupos y con `hold` lo que
queda fuera no se publica. En el PR 107, con un tope de 20:

| Quién agrupa | Grupos | Fuera del tope |
|---|---|---|
| Cercanía | 17 | 0 |
| Solo el agrupador | 26 | 6 |
| Los dos | 14, el mayor de 7 hallazgos | 0 |

- **D8. Se suman los dos.** Un grupo son los hallazgos unidos por cercanía o por el
  agrupador. Que la cercanía mezcle no importa: el verificador separa los defectos (D3).
- **D9. El agrupador propone y el verificador decide.** Solo se funde lo que el verificador
  pone en un mismo defecto. Sigue valiendo la D6.
- **D10. Dos pasadas de `deepseek-v4-flash-revisor`, a la vez.** Se une lo que junte
  cualquiera. No recibe código, solo los hallazgos. Con menos de dos candidatos no se llama.
- **D11. Si falla, la cercanía.** Una respuesta que no se entiende, un error o falta de
  presupuesto no paran la review.
- **D12. Grupos de 15 como mucho.** Es el mayor que ya había. Si al sumar se pasa, valen los
  de cercanía para esos hallazgos: un grupo enorme agotaría los turnos del verificador.

Se calcula una vez por review, dentro de `verify`, y de ahí salen el tope y las llamadas.
`verify_site` pasa a admitir hallazgos de varios ficheros, con el *hunk* de cada uno. El
modelo es un dial propio, `llm_model_grouper`, con `off` para volver a la cercanía; llega a
las bases con una migración. Cuesta entre 0,1 y 0,3 créditos por review y tarda lo que la
pasada más lenta, de 2 a 67 segundos.

**Riesgos.** La cifra del PR 107 es optimista, porque el modelo se eligió con él. El 151 solo
tiene una pareja repetida: prueba que no mezcla, no que lo junte todo. Y las respuestas del
agrupador entran en las grabaciones, así que cambiar su instrucción obligará a regrabar.

**Hecho cuando** un repetido en otro fichero sale una vez, un fallo del agrupador deja los
grupos de hoy y ninguno de los 24 defectos se pierde.

## Criterios de hecho

- `m-pedido` deja un hallazgo por defecto en `precio.py:8`, `cobro.py:8` y `stock.py:24`.
- `l-inventario` verifica todos sus sitios `P0`–`P2` sin pasar del tope.
- `token-en-bitacora` se publica.
- En los siete casos, los encontrados en `merged` y en lo publicado no bajan respecto al
  ADR-0088, y las llamadas del verificador bajan.
- Un sitio con dos defectos reales conserva los dos (test con uno de los medidos).
- `make ci` en verde, con las grabaciones regrabadas.

## Preguntas abiertas

Ninguna. Resueltas al aprobar, el 2026-12-31: se hacen los dos cortes, con el A primero, y
se regraba una sola vez, al final del B y con los modelos baratos ya en la rama. Hasta
entonces el CI de la rama queda en rojo en `test_toda_grabacion_oficial_se_puede_medir`.
