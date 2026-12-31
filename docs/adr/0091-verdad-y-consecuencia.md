# ADR-0091 — El verificador dice si es verdad y qué consecuencia tiene

- **Estado:** Aceptado
- **Fecha:** 2026-12-31

Amplía el [ADR-0074](0074-el-gate-deja-en-hold-lo-que-no-se-pudo-verificar.md) y precisa el
[ADR-0089](0089-el-tope-cuenta-sitios.md) y el [ADR-0090](0090-un-veredicto-por-defecto.md).
Sale de la [097](../iniciativas/archivo/097-verdad-y-pertinencia/spec.md).

## Contexto

`confirmed` quería decir «el hecho es verdad», y se publicaba igual una duplicación que un
fallo. En los 17 hallazgos de criterio del PR 107, `glm5.3-flash` confirmaba 19 de 34
veredictos; `glm5.4`, 5. Además, `_adjudicate` tiraba veredictos razonados porque la cita
traía la ruta y el texto, pero no la línea.

## Decisión

- **Un `confirmed` lleva `impact`:** `failure`, `upkeep`, `intended` o `preexisting`. Es una
  lista cerrada y comprobable leyendo, no una nota.
- **Solo `failure` llega al PR.** Los otros bajan a `P3`, no se publican (`gate:impact`) y
  siguen en la ficha con su motivo. La cabecera del comentario los cuenta aparte.
- **Lo grave no se toca.** Un `P0` o un tema protegido se trata como `failure`.
- **Ante la duda, `failure`.** Si falta `impact`, se pide una vez; si insiste, cuenta así.
- **El escenario de tres partes solo se exige a `failure`**, que es a quien se lo pide el
  contrato. Tampoco a un `P0` o un tema protegido con otro `impact`: se publica con su
  severidad y escala. Exigírselo lo degradaba, y un degradado nunca llega a una persona.
- **Una cita sin línea se completa** buscando su texto literal en lo que el verificador leyó
  o en el *hunk*. Por parecido no vale. Refutar sigue pidiendo toda la prueba.
- **La migración `0037`** añade el campo al contrato publicado y conserva lo editado.

## Consecuencias

- En la prueba sobre el PR 107 (una pasada, `glm5.3-flash`), de los 17 de criterio se
  publicaría 1, y el defecto real sale en sus dos hallazgos.
- Un fallo mal clasificado no llega al PR. Queda en la ficha, que es donde hay que mirar si se
  sospecha.
- El *prompt* del verificador cambia: entra en la misma regrabación que la 096.

## Alternativas descartadas

- **Publicar lo de mantenimiento como `P3`.** Deja en el PR buena parte del ruido.
- **Un «merece comentario» de sí o no.** Es gusto del modelo, y no dice por qué.
- **Un *sandbox* para el verificador.** De 34 hallazgos, solo 2 pedían ejecutar algo.
- **Aceptar una cita parecida.** Una cita inventada pasaría por buena.
