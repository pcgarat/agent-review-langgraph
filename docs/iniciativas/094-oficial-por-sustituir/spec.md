Última modificación: 2026-12-28 | Creado: 2026-12-28

# Avisar cuando hay que sustituir una grabación oficial

> **Estado:** borrador

## Objetivo

Que se sepa, sin tener que medir ni acordarse, qué grabaciones oficiales del gold set han
dejado de valer y por qué. El aviso sale en Evaluaciones y en el CI, y regrabar lo sigue
decidiendo una persona.

Una oficial guarda las respuestas de un modelo a unas preguntas concretas. Deja de valer
por tres motivos:

| Qué cambia | Qué pasa hoy | Con la [093](../093-grabacion-oficial-medible/spec.md) |
|---|---|---|
| El caso (`diff.patch` o `scope`) | La lista de casos dice «caducada» | Además, falla el CI |
| Lo que se pregunta (guía, prompt, `max_tokens`, contrato de salida, roster) | Solo se ve al medir: «No se pudo medir» | Falla el CI. El escritorio no lo dice |
| El modelo de un rol | Nada avisa. Se mide con las respuestas del modelo anterior y la nota parece buena | Igual |

El tercero es la deuda D47 de [arquitectura](../../arquitectura.md). Es el peor de los
tres, porque da un número válido que habla de otro modelo.

El 2026-12-28 se reprodujeron las 20 oficiales que lee alguna configuración y todas se
pueden medir. De ninguna se sabe por su fichero con qué modelo se grabó.

## No-objetivos

- Regrabar solo. Cuesta dinero y lo decide una persona.
- Caducar por antigüedad. Si no cambian ni la pregunta ni el modelo, una grabación vieja
  vale.
- Meter el modelo en la huella (`prompt_fingerprint`). Invalidaría de golpe todas las
  grabaciones.
- Detectar que el proveedor cambia un modelo sin cambiarle el nombre. Solo se ve midiendo
  en vivo.
- Vigilar los casos apartados. `make eval-apartados` ya dice `no medible`, y enseñar más
  daría pistas sobre ellos.
- Avisar de que el `eval-worker` va atrasado (093 D10).

## Decisiones

Propuestas; se aprueban con la spec.

- **D1. La grabación guarda el modelo de cada rol.** Clave nueva `models` en el
  `recorded*.json`, con los roles que hicieron alguna llamada. No entra en ninguna huella.
  Una grabación sin la clave se lee y se reproduce como hoy, y sus bytes no cambian.
- **D2. Se compara con el modelo de fábrica.** Es con lo que mide el gold set. Un modelo
  publicado en Configuración no cuenta: tampoco lo mide. Solo se miran los roles que
  están en la grabación.
- **D3. Los ficheros de hoy no se tocan.** Su modelo se busca en la candidata de Postgres
  con el mismo contenido, que sí lo guarda (`config.models`). Si no la hay, el estado es
  «modelo desconocido». Escribirlo en el fichero rompería la comparación por contenido de
  la 093 (D6 y D8).
- **D4. Cuatro estados, con su motivo.**

  | Estado | Cuándo | Qué se hace |
  |---|---|---|
  | `vale` | Se puede medir y el modelo es el de fábrica | Nada |
  | `sustituir` | No se puede medir | Regrabar |
  | `conviene` | Se puede medir, pero algún rol cambió de modelo | Regrabar cuando se quiera medir el modelo nuevo |
  | `desconocido` | Se puede medir y no se sabe el modelo | Nada; se resuelve al regrabarla |

  Si se dan los dos motivos, gana `sustituir`.
- **D5. El motivo dice lo que se sabe.** La reproducción se para en la primera pregunta
  que no casa, así que nombra ese rol y no una lista completa. Tampoco distingue si
  cambió la guía, el código o el roster: «lo que se pregunta a `correctness` ya no es lo
  que se grabó». Con el modelo sí es exacto: rol, modelo grabado y modelo de fábrica.
- **D6. Una sola función da el estado.** Vive en `eval_jobs`, usa la de la 093 (OM1) y la
  comparten la API y la consola. No llama al modelo ni guarda una corrida.
- **D7. El escritorio lo pide aparte.** Reproducir las 20 tarda unos 5 segundos, demasiado
  para la lista de casos. La lista sale como hoy y los estados llegan después. `web`
  guarda el resultado en memoria mientras no cambien el código, el caso ni la grabación.
- **D8. Dónde se ve.** En Evaluaciones, un aviso con cuántas hay que sustituir y cuántas
  conviene. En **Casos de prueba**, la etiqueta en cada grabación, con el motivo. Sin
  nada que sustituir, no sale el aviso. `desconocido` va en gris y no cuenta.
- **D9. Del aviso a la grabación.** «Grabar de nuevo» abre el formulario Medir relleno con
  esos casos y su configuración; la estimación y la confirmación son las de siempre. La
  grabación completa no se graba desde el escritorio: se enseña la orden
  `make eval-completa CASE=…`.
- **D10. En el CI, el modelo avisa y no bloquea.** `sustituir` ya lo bloquea el test de la
  093 (D9). `conviene` deja una anotación en el PR: la medida sigue siendo reproducible y
  cambiar de modelo no obliga a pagar ese día. El CI no tiene base, así que allí una
  grabación sin `models` sale `desconocido`.
- **D11. Si `web` lleva otro código que la rama, se dice.** Los estados se calculan con el
  código de la imagen. Se usa la comparación de la 093 (D4).

## Diseño o contrato

`GET /api/goldset/recordings/status`, con sesión, devuelve una fila por grabación oficial:

| Campo | Qué dice |
|---|---|
| `case`, `recording` | El caso y el fichero |
| `state` | `vale`, `sustituir`, `conviene` o `desconocido` |
| `reason` | El motivo en una frase; vacío si vale |
| `models_changed` | Por rol, `recorded` y `factory`; solo los que difieren |
| `config` | Con qué se regraba: `grafo`, `correctness` o `completa` |

La respuesta lleva además `code_matches`, como en la 093. Si Postgres no responde, los
estados salen igual y las grabaciones sin `models` quedan en `desconocido`.

`make eval-oficiales` imprime lo mismo en la consola. Sale `2` si alguna está en
`sustituir` y `0` en el resto de casos. El CI la ejecuta y convierte cada `conviene` en
una anotación.

`recorded_referencia.json` no entra: ninguna configuración la lee (093 D7).

## Riesgos

- **Nace casi ciega para el modelo.** Hasta regrabar, las oficiales sin candidata salen
  `desconocido`. Se ve en gris, sin decir que valen.
- **`main` casi nunca enseñará `sustituir`.** El CI de la 093 lo para antes. En el
  escritorio se verá sobre todo al trabajar en una rama, tras `make up`. El valor
  permanente es `conviene`.
- **Aviso que se ignora.** Si `conviene` dura meses, deja de leerse. Por eso no cuenta
  `desconocido` y desaparece al regrabar.
- **Estado falso por `web` atrasado.** Lo cubre D11.

## Criterios de hecho

- Al cambiar de fábrica el modelo de un rol, las grabaciones con `models` que lo usan
  salen `conviene`, con los dos nombres, en el escritorio y en la consola. El CI deja la
  anotación y no falla.
- Al cambiar la guía de una persona, las que la llaman salen `sustituir` sin haber lanzado
  una medición.
- Una grabación nueva lleva `models`, y sus huellas son las mismas que sin la clave.
- Las 20 oficiales de hoy se siguen midiendo y sus ficheros no cambian.
- Desde el aviso se llega al formulario relleno, y nada se graba sin confirmar.
- Ninguna comprobación llama al modelo ni guarda una corrida.
- La D47 sale de `docs/arquitectura.md` y la ayuda deja de decir que un cambio de modelo no
  avisa.

## Preguntas abiertas

Ninguna bloquea el borrador. Cada una lleva la respuesta que se propone.

1. **¿Un cambio de modelo debe bloquear el CI?** Propuesta: no (D10). Bloquear garantiza
   que la nota de `main` es la del modelo de fábrica, pero obliga a regrabar en el mismo PR
   que cambia el modelo.
2. **¿Se regraban las que salgan `desconocido`?** Propuesta: no solo por esto. Se resuelven
   la próxima vez que haya que regrabarlas.

## Dependencias

Va después de la [093](../093-grabacion-oficial-medible/spec.md): usa su función (OM1), su
test del CI (OM2) y su comparación de código (OM4).
