Última modificación: 2026-12-31 | Creado: 2026-12-31

# Un sitio del código, un veredicto

> **Estado:** aprobada (2026-12-31)

## Objetivo

Que el mismo defecto, visto por varias personas, sea un solo hallazgo: que gaste una
verificación, reciba un veredicto y salga una vez. Y que un defecto que el verificador
confirma no desaparezca por el formato de su respuesta.

### Qué falla hoy

El merge solo une títulos idénticos
([ADR-0014](../../adr/0014-criterio-de-merge-entre-personas.md)). Cada persona redacta el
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
   [ADR-0088](../../adr/0088-la-fabrica-verifica-p2-y-retiene.md) lo que queda fuera del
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
  [088](../archivo/088-evaluador-que-afina-el-grafo/spec.md).
- Parecido de texto o un nodo nuevo con modelo para fundir. Los descartaron el ADR-0014,
  el [ADR-0077](../../adr/0077-el-resumen-publica-un-cupo.md) y la retirada de la 072.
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
  veces, no se funde y queda `unproven`. Los *grounded* y los que no son candidatos no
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
