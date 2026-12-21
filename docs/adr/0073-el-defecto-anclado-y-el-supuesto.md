# ADR-0073 — El defecto anclado se emite; el que depende de código ausente, no

- **Estado:** Aceptado
- **Fecha:** 2026-12-12

Extiende [ADR-0070](0070-el-defecto-anclado-es-hallazgo.md). El 0070 sigue
aceptado: un defecto anclado sigue siendo un hallazgo. Este ADR añade la
segunda mitad de la regla, que el 0070 dejó abierta.

## Contexto

El 0070 retiró la frase que prohibía dejar en `residual_risks` un defecto ya
anclado «porque el llamador sigue sin leer». En el gold set, con diffs pequeños
de un solo lote, eso recuperó dos defectos reales
(`token-en-bitacora` y `transferencia-no-rastreada`).

En un PR grande esa misma frase se vuelve una fábrica de condicionales. En la
review del [PR 107](https://github.com/pcgarat/agent-review-langgraph/pull/107)
se publicaron 65 hallazgos; 6 eran reales, todos P3. Unos 7 describían un fallo
que solo aparece «si el padre reconstruye el objeto en cada render» o «si el job
se reentrega», sin haber leído ese padre ni ese job. La etiqueta `outside_diff`
tampoco los paraba: se ponía cuando el fichero no estaba en el lote, no cuando
la línea citada no estaba en el diff del PR, y no cambiaba ninguna decisión.

La regla del 0070 confunde dos cosas distintas. «No he leído el llamador» es un
hueco de alcance, y en un defecto ya anclado es inocente. «Solo hay defecto si
el llamador hace X» es una premisa sobre código que el revisor no tiene, y ahí
el hallazgo es la suposición, no el defecto.

## Decisión

1. **Dos ramas, no una.** Si las líneas del mensaje ya muestran el resultado
   incorrecto, el defecto se emite y el alcance no leído (quién persiste, quién
   llama) va a `residual_risks`, al lado. Si el resultado incorrecto solo
   aparece al suponer cómo se comporta un código que el mensaje no trae, no hay
   hallazgo: esa suposición es la nota. La frase del 0070 que prohibía dejar el
   defecto en la nota por tener el llamador sin leer se retira en las dos ramas,
   con y sin herramientas.
2. **Nada que no tenga resultado observable es un hallazgo.** Un hueco de test,
   un helper duplicado o un coste van a `testing_gaps` o a `residual_risks`.
   Hace falta el resultado incorrecto que alguien pueda observar.
3. **La segunda red es el verificador, no un parser.** Un «si el llamador…» mal
   escrito no se detecta con una expresión regular. El verificador de la
   [iniciativa 073](../iniciativas/archivo/073-verificador-que-lee/spec.md) lee el
   código del que depende la premisa.
4. **`context_scope` lo calcula el código.** El merge, una sola vez, con las
   líneas añadidas del diff de la review: la línea citada está entre ellas →
   `in_diff`; si no, o si la ruta no está → `outside_diff`. El valor que mande
   el modelo se ignora; el de tooling se conserva porque ya lo calculó con su
   reancla. La etiqueta «fuera del diff» vuelve a significar lo que dice.

## Consecuencias

- Cambia la huella del *replay*
  ([ADR-0017](0017-replay-determinista-con-fingerprint.md)): cambian las dos
  ramas del presupuesto, la cola y el `pr-context` de las personas. `make eval`
  aborta hasta `make eval RECORD=1`.
- **2026-12-12.** La regrabación está hecha. `token-en-bitacora` sigue en
  hallazgos y el defecto de la transferencia sigue publicado. El caso sintético
  con la forma del 107 (`tests/eval/gold/l-despensa`) conserva su recall y pierde
  los condicionales sobre el lote que no traía el llamado: 7 publicados y 4
  falsos de referencia pasan a 6 y 3.
- El modelo ahora tiene que decir «no lo sé» en vez de publicar la conjetura.
  Es el riesgo de que aparque un defecto real: se mira en la regrabación, y si
  ocurre se corrige la frase, no se añade un parser.
- La etiqueta «fuera del diff» deja de depender del reparto en lotes. Un
  fichero de otro lote sigue `in_diff` si su línea está en el diff del PR.

## Alternativas descartadas

- **Prohibir cualquier condicional en un hallazgo.** Un P2 que ya muestra el
  resultado incorrecto y además depende de código no leído es un hallazgo
  legítimo; prohibirlo entero devuelve el problema que el 0070 resolvió.
- **Detectar el condicional con una expresión regular.** «Si el padre…», «si el
  job…», «cuando el llamador…»: la prosa no se cierra con patrones, y un falso
  positivo tira un defecto real.
- **Que el verificador decida la admisión.** Solo ve lo que ya entró; no puede
  recuperar lo que se quedó en la nota.
- **Quitar `context_scope` del contrato.** El modelo sigue declarándolo y las
  lentes de fábrica lo piden; el valor se ignora. Borrarlo del esquema sería
  otra migración de diales sin cambiar la etiqueta.
