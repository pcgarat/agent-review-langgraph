# ADR-0093 — El verificador ve el cambio entero y lo grave no se calla

- **Estado:** Aceptado
- **Fecha:** 2026-12-31

Amplía el [ADR-0091](0091-verdad-y-consecuencia.md) y precisa el
[ADR-0088](0088-la-fabrica-verifica-p2-y-retiene.md). Sale de la enmienda de la
[097](../iniciativas/archivo/097-verdad-y-pertinencia/spec.md), que guarda la medida.

## Contexto

Con `hold`, un veredicto equivocado o mal citado esconde el hallazgo. Se vieron tres casos:

- **La causa en otro fichero del PR.** El verificador recibe el *hunk* de los ficheros de sus
  hallazgos y lee los demás como están en `head`. Un fallo que provoca otro fichero del mismo
  cambio le parecía código de siempre: lo juzgaba bien 1 vez de 8.
- **Fallos confirmados que caían por la cita.** La ruta venía abreviada, o era de un fichero que
  solo había salido en un `grep`.
- **Un secreto escrito en un log**, que en dos de tres pasadas quedó en «no puedo probarlo ni
  descartarlo» y no se publicó.

## Decisión

- **Un fichero que el PR cambia se lee con su diff**, detrás del contenido y una sola vez.
- **La instrucción dice que la causa puede estar en otro fichero del cambio:** ahí `intended` y
  `preexisting` no valen. La migración `0039` la añade al contrato publicado.
- **Una ruta abreviada se completa** si solo un fichero servido acaba así.
- **Una cita que no prueba se devuelve una vez**, y solo si el defecto se publicaría como fallo.
  Un `grep` sigue sin ser prueba. Si el modelo insiste, `unproven`.
- **Un `P0` o un tema protegido sin decidir se publica un escalón abajo**, con su motivo. Es solo
  para un `unproven` que contestó el modelo; lo refutado y lo que cae por la cita se retienen.

## Consecuencias

- El defecto cruzado se juzga bien 23 veces de 24. En las grabaciones `completa` salen entre uno
  y dos falsos más.
- Quien abre muchos ficheros cambiados gasta algo más de lo que el bucle deja leer.
- Una cita mal puesta cuesta un turno más, como mucho uno por sitio.
- Cambia la instrucción: obliga a regrabar.

## Alternativas descartadas

- **Mandar el diff entero en la pregunta.** En un PR grande lo pagan todas las llamadas.
- **Solo el diff, sin la frase.** Acierta 17 de 24.
- **Dar por buena la cita de un `grep`.** Una coincidencia suelta no enseña el código que la rodea.
- **Publicar todo lo que quede sin decidir.** Devuelve el ruido que quitó el ADR-0088.
- **Un *sandbox*.** Ejecutar habría zanjado 2 de los 34 hallazgos del PR 107.
