Última modificación: 2026-12-31 | Creado: 2026-12-31

# El verificador dice si es verdad y si merece un comentario

> **Estado:** implementada (2026-12-31)
>
> **Implementada:** 2026-12-31, en el PR #157. `impact` y el cambio entero viven en
> `adapters/llm_verifier.py`; las citas, en `adapters/citation_lines.py`; la publicación, en
> `policy/engine.py`; el contrato, en las migraciones `0037` y `0039`.

## Objetivo

Que un hallazgo cierto pero sin consecuencias no se publique como defecto, y que un
veredicto bien razonado no se pierda porque a la cita le falta el número de línea.

### Qué falla hoy

El verificador responde una sola pregunta: ¿se sostiene la hipótesis? «Este código está
duplicado» se sostiene, así que sale `confirmed` y se publica igual que un fallo.

Medido el 2026-12-31 sobre los 34 hallazgos del PR 107, con dos pasadas de cada modelo. La
clasificación por tipo es de una sola lectura, hecha por Claude.

| Tipo de hallazgo | Hallazgos | `glm5.3-flash` confirma | `glm5.4` confirma |
|---|---|---|---|
| Se decide leyendo el código | 13 | 4 de 26 | 4 de 26 |
| De criterio: el hecho es cierto y se discute si es un defecto | 17 | 19 de 34 | 5 de 34 |
| Ejecutar podría ayudar | 4 | 6 de 8 | 1 de 8 |

Leyendo hechos los dos modelos empatan. La diferencia está en el criterio, y el modelo
barato, que será el de fábrica, confirma casi cuatro veces más.

El segundo problema es el formato. `_adjudicate` baja a `unproven` lo que no trae citas
`ruta:línea`:

| Veredicto del modelo (los dos modelos) | Total | Bajan a `unproven` | De ellos, por la cita |
|---|---|---|---|
| `confirmed` | 39 | 26 | 14 |
| `refuted` | 81 | 57 | 57 |

El motivo más común es una cita con la ruta y el texto, pero sin la línea:
`nodeLog.ts (reasoningNode): "return 'reviewer'"`.

## No-objetivos

- Un *sandbox* para el verificador. De los 34 hallazgos, solo 2 pedían ejecutar algo, y
  uno de ellos necesitaba un navegador.
- Que las personas propongan menos hallazgos de mantenibilidad. Es trabajo de sus guías.
- Agrupar hallazgos lejanos o de varios ficheros. Va en la 096, si se aprueba.
- Cambiar la severidad desde el verificador. La sigue decidiendo la política.

## Decisiones

Aprobadas con la spec el 2026-12-31, con tres límites: bajar y no borrar, no tocar `P0`
ni temas protegidos, y no perder ninguno de los 24 defectos.

- **D1. Dos respuestas por defecto.** `verdict` sigue diciendo si el hecho es verdad. Un
  campo nuevo, `impact`, dice qué consecuencia tiene. Solo se pide con `confirmed`.
- **D2. `impact` es una lista cerrada**, no un «sí o no» ni una nota. Cada valor se puede
  comprobar leyendo:

  | Valor | Cuándo |
  |---|---|
  | `failure` | Una entrada o un estado concretos dan un resultado incorrecto, pierden datos, abren un agujero o impiden usar algo |
  | `upkeep` | Es cierto, pero habla de duplicación, estilo, complejidad, documentación o falta de tests |
  | `intended` | El código, su contrato o un test dicen que se hace así a propósito |
  | `preexisting` | La base ya lo hacía y el PR no lo empeora |

- **D3. Solo `failure` se publica como defecto.** Los otros tres bajan a `P3`, no
  salen en el PR y siguen en la ficha, con su motivo.
- **D4. Lo grave no se esconde por `impact`.** Un `P0` o un tema protegido se publica
  aunque el modelo diga otra cosa. Los *grounded* no pasan por el verificador.
- **D5. Ante la duda, se publica.** Si `impact` falta o no es uno de los cuatro, se pide
  corregirlo una vez. Si insiste, cuenta como `failure`.
- **D6. El escenario de tres partes solo se exige a `failure`.** Una duplicación no tiene
  entrada ni resultado incorrecto. La D7 de la
  [096](../096-un-veredicto-por-sitio/spec.md) (publicar degradado un confirmado sin
  escenario) queda solo para `failure`. Enmienda del 2026-12-31: vale también para lo grave de
  la D4, que con otro `impact` conserva su severidad y escala.
- **D7. Una cita sin línea se completa buscando su texto.** Si trae la ruta y un texto
  literal de al menos 12 caracteres sin contar espacios, y ese texto está en un fichero que
  el verificador leyó, se le añade la línea. Si aparece varias veces, vale la más cercana al
  hallazgo. Si no aparece, la cita sigue sin valer: no se acepta por parecido.
- **D8. Refutar sigue pidiendo toda la prueba.** Completadas las citas, una que no se
  sostenga tumba el `refuted`, como hoy.
- **D9. D7 no se entrega sin D1–D3.** De los 14 `confirmed` perdidos por la cita, D7
  recuperaría unos 7, y al menos la mitad son avisos de duplicación. Sola, metería ruido.

## Diseño o contrato

La salida del verificador gana un campo:

```json
{
  "defects": [
    {
      "ids": ["correctness-3", "arch-1"],
      "verdict": "confirmed|refuted|unproven",
      "impact": "failure|upkeep|intended|preexisting",
      "failure_scenario": "solo con failure: entrada/estado -> file:line -> resultado",
      "evidence": ["file:line cita textual"],
      "reason": "breve"
    }
  ]
}
```

- **`VerificationResult`** guarda `impact`, vacío por defecto, para que un *checkpoint* o
  una grabación de antes se lean igual. Vacío se trata como `failure`.
- **`LlmVerifier`** completa las citas (D7) al traducir la respuesta. Busca con el lector ya
  anclado al commit, sin gastar turnos ni llamadas al modelo.
- **`_adjudicate`** pide el escenario según D6.
- **El motor de política** recibe el motivo y retiene con una regla propia,
  `gate:impact`, para contarlo aparte de `gate:hold` en el resumen.
- **El contrato publicado** cambia con una migración que conserva lo editado, como la
  `0036`. Número: el siguiente libre.
- **La ficha** enseña el motivo: «cierto, pero no es un fallo», «es así a propósito» o «ya
  estaba antes del PR».

También cambian `node_prompts.py`, `personas/verifier.md`, el barrido, el examen, la ayuda
del escritorio, `CONTEXT.md` y un ADR nuevo.

Va en la rama de la 096 y **antes de regrabar**: cambia el *prompt* del verificador, así que
hacerlo después invalidaría las catorce grabaciones otra vez.

## Riesgos

- **Esconder un fallo real llamándolo `upkeep`.** Es el riesgo principal. Lo limitan D4 y
  D5, y se mide: ningún defecto del gold set puede dejar de publicarse.
- **El gold set no lo ve todo.** Sus 24 defectos son resultados incorrectos; ninguno es de
  duplicación o de falta de tests. No dirá si se esconde un comentario de mantenibilidad que
  alguien quería. Para eso hacen falta las marcas de una persona en el PR 107.
- **El modelo barato puede no distinguir.** Si llama `failure` a todo, no se gana nada. Se
  comprueba en el PR 107 antes de pagar las catorce grabaciones.
- **La cifra de D7 es una estimación.** Completando citas pasarían 23 de los 71 veredictos
  caídos por ellas. Se calculó con los ficheros del PR, porque los datos no guardan qué leyó
  el verificador; lo real puede ser menos.
- **Es un solo PR**, casi todo de interfaz.

## Criterios de hecho

- En los siete casos, los 24 defectos se siguen publicando.
- En el PR 107, con `glm5.3-flash`, los de criterio que se publicarían bajan al nivel de
  `glm5.4` (5 de 34) o menos.
- El defecto real de ese PR (relanzar un caso que no existe borra la review y no encola
  otra) se publica.
- Tests de cada valor de `impact`, de D4 y D5, y de las citas: texto que está, que no está,
  repetido y de un fichero no leído.
- `make ci` en verde con las grabaciones nuevas.

## Prueba en el PR 107

Hecha el 2026-12-31 con `glm5.3-flash`, una pasada sobre los 17 hallazgos de criterio y los 2
del defecto real: 50 llamadas y 2,56 créditos.

| Hallazgos | Se publican | Bajan por `impact` | Retenidos por `hold` | Refutados |
|---|---|---|---|---|
| 17 de criterio | 1 | 6 | 9 | 1 |
| 2 del defecto real | 2 | 0 | 0 | 0 |

El que se publica es «Relanzar de un caso goldset ignora el motor publicado». Es una sola
pasada: dice que el modelo barato distingue, no con qué frecuencia. La spec preveía 68
veredictos en dos pasadas; se recortó porque cada veredicto son unas 3,5 llamadas.

## Enmienda: que el verificador vea el cambio entero

> Propuesta y aprobada por Paco el 2026-12-31. La decisión está en el
> [ADR-0093](../../../adr/0093-el-verificador-ve-el-cambio-entero.md).

Al regrabar, el verificador juzgó mal `transferencia-no-rastreada`: el fallo se nota en
`transferencia.py` y su causa está en `politica.py`, que el mismo PR cambia. Y en el PR 107 dos
fallos confirmados no se publicaban por cómo venía escrita la cita.

- **D10. Un fichero que el PR cambia se lee con su diff.** Cuando el verificador abre uno que no
  es de sus hallazgos, recibe detrás el *hunk* de ese fichero, una sola vez. No va en la
  pregunta inicial: en un PR grande lo pagarían todas las llamadas.
- **D11. La causa puede estar en otro fichero del cambio.** La instrucción dice que `intended` y
  `preexisting` no valen si otro fichero de este cambio provoca el fallo o lo hace más frecuente.
- **D12. Una ruta abreviada se completa.** `ReviewLog.tsx:203` pasa a la ruta entera si solo un
  fichero de los leídos o del *hunk* acaba así. Con dos candidatos se queda como vino.
- **D13. Una cita que no prueba se devuelve una vez.** Si un fallo confirmado cita un fichero que
  solo salió en un `grep`, o no trae ninguna cita, se le pide abrirlo o quitar la cita, como ya
  se hace con `impact` (D5). Si insiste, queda `unproven`. Un `grep` sigue sin ser prueba.

- **D14. Lo grave sin veredicto no se esconde.** Un `P0` o un tema protegido que el verificador
  no puede probar ni descartar se publica un escalón abajo, dicho así, como el que no se pudo
  leer. Matiza el [ADR-0088](../../../adr/0088-la-fabrica-verifica-p2-y-retiene.md). Lo refutado y
  lo que cae por la cita se siguen reteniendo.

### Medida de la enmienda

Hecha el 2026-12-31 con `glm5.3-flash` y un prototipo de D10 a D13 fuera del repo. D14 no está
en el prototipo: solo se ha contado.

**El defecto cruzado**, en los dos sitios donde lo juzgaba mal. Cuenta si el modelo llama `failure` a
todos los hallazgos del sitio:

| Variante | Sitios bien juzgados |
|---|---|
| Sin la enmienda | 1 de 8 |
| Solo D10 | 17 de 24 |
| D10 y D11 | 23 de 24; en el otro, uno de los tres hallazgos sí sale `failure` |

**El gold set entero**: las catorce grabaciones con el verificador en vivo y lo demás reproducido,
en tres pasadas de cada variante. Son 24 defectos; «falsos» son los publicados.

| Grabación | Encontrados hoy | Con la enmienda | Falsos hoy | Con la enmienda |
|---|---|---|---|---|
| `grafo` | 22, 22 y 21 | 23, 23 y 23 | 13, 12 y 16 | 12, 13 y 13 |
| `completa` | 24, 24 y 24 | 24, 24 y 24 | 8, 8 y 7 | 10, 9 y 9 |

El que falta en `grafo` es `tramo-incluye-el-techo`, que no propuso ninguna persona. En
`completa` salen entre uno y dos falsos más.

**Lo grave sin veredicto (D14)**, contado sobre esas mismas 84 corridas: se escondió tres veces.
Dos eran `token-en-bitacora`, un defecto real, y una era una trampa. Son pocos casos.

**Los 34 hallazgos del PR 107**, en tres pasadas de cada variante:

| Variante | Comentarios publicados | Fallos confirmados que caen por la cita |
|---|---|---|
| D10, D11 y D12 | 3, 5 y 3 | 2 |
| Las cuatro | 4, 5 y 3 | 1 |

El defecto real de ese PR se publica en las seis pasadas. En una pasada de «las cuatro», un sitio con
cuatro hallazgos se quedó sin veredicto por un error del proveedor; en las otras cinco ninguno
de los cuatro se publica.

**Las catorce, regrabadas** el 2026-12-31 con la enmienda entera, con otras propuestas de las
personas. «En el PR» es tras el cupo del comentario; la tabla de arriba cuenta antes de él.

| Grabación | Encontrados | Falsos | Falsos en el PR |
|---|---|---|---|
| `grafo` | 23 | 18 | 14 |
| `completa` | 24 | 9 | 9 |

- **El que falta** es otra vez `tramo-incluye-el-techo`, que no propuso nadie.
  `transferencia-no-rastreada` se confirma en las dos.
- **Dos defectos salían como perdidos y como falsos a la vez**, `embargo-sin-exceso` y
  `agotado-como-ok`: se publicaban con palabras que su etiqueta no reconocía. Se ampliaron las
  etiquetas; sin eso, `grafo` marcaba 21 y 20.
- **En `grafo` las personas propusieron más:** 126 hallazgos frente a 107. De los 18 falsos, 8
  son `P3`, que no pasan por el verificador.
- **La enmienda añade uno o dos falsos.** Sobre estas mismas propuestas, en tres pasadas, el
  verificador de antes deja 17, 19 y 19, y el nuevo 20, 20 y 19. Los dos encuentran 23.
- **El límite de 14 falsos en `grafo` se cumple en el PR, no antes del cupo**, que es como se
  contó al fijarlo: ahí son 18. Se da por bueno porque el aumento viene de las personas.
- **`impact` no esconde ninguno de los 24.**

**El *sandbox* sigue sin compensar.** Ejecutar código habría zanjado 2 de los 34 hallazgos: los
que el verificador confirma en unas pasadas y en otras no por no poder seguir el caso hasta el
final. En el resto con dudas se discute la intención, y eso no se resuelve ejecutando.

**Riesgos.** El texto de D11 se escribió mirando este defecto. Que no meta ruido en los otros
casos es lo que comprueba la tabla del gold set. Cambia la instrucción, así que hay que migrar
el contrato publicado y regrabar las catorce.

**Hecho cuando** en las grabaciones nuevas `transferencia-no-rastreada` se confirma en
`transferencia.py`, no se pierde ningún defecto que alguna persona propusiera, y los falsos
publicados no pasan de 14 en `grafo` ni de 11 en `completa`.

## Preguntas abiertas

Ninguna. Resueltas al aprobar, el 2026-12-31: `upkeep` se queda en la ficha y no se publica.
Con eso, las marcas de los 17 de criterio dejan de ser un requisito.
