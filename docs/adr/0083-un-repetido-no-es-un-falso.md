# ADR-0083 — Un hallazgo repetido se cuenta aparte, no como falso positivo

- **Estado:** Aceptado
- **Fecha:** 2026-12-27

Complementa el [ADR-0025](0025-matcher-del-gold-set-mide-el-defecto.md), que sigue
vigente: la atribución 1:1 y las dos anclas no cambian.

## Contexto

El ADR-0025 dice qué hallazgo se queda cada etiqueta, pero no qué son los que sobran.
Hasta ahora eran todos falsos positivos. Con un solo revisor apenas se notaba. Con el
grafo entero, varias personas ven el mismo defecto y lo dicen con títulos distintos: el
segundo hallazgo de un defecto real contaba como falso y, si era P0 o P1, hacía saltar
el control `trampa`.

Medido el 2026-12-27 sobre las grabaciones de los siete casos: 33 de los 100 falsos de
`grafo` y 45 de los 107 de `completa` repetían un defecto que su etiqueta ya reconocía.
La cifra de falsos no decía cuánto era ruido inventado y cuánto repetición, que se
arreglan en sitios distintos.

## Decisión

1. **Un repetido es una clase propia.** Un hallazgo sin atribuir que casa una etiqueta
   `expected` cuenta en `repeated`: ni acierto ni falso. No entra en la precisión, ni en
   el numerador ni en el denominador, ni hace saltar el control `trampa`.
2. **Repetir una trampa sigue siendo falso.** Suma en `fp` y en `fp_labeled_repeated`;
   `fp_labeled` cuenta trampas distintas. Repetir un `acceptable` es tolerable.
3. **Una sola regla.** Vive en `harness.match()` y la usan la cabecera, los tres puntos
   de medida, el reparto por persona y el examen por nodo. En el reparto por persona, un
   repetido es el de esa persona consigo misma.
4. **El criterio tiene versión.** El informe guarda `criterion` (`harness.CRITERION`) y
   uno sin el campo es de la versión 1. `compare()` entre versiones distintas da
   `no concluyente`, con su motivo. Las corridas guardadas no se recalculan.
5. **`repeated` no entra en el veredicto.** Se enseña junto al coste y lo juzga una
   persona.

## Consecuencias

- El recall no se mueve: la atribución sigue siendo 1:1 y repetir no suma aciertos.
- La precisión sube sin que la review haya cambiado. Por eso las medidas de antes no se
  comparan con las de después, y hay que volver a medir para tener punto de partida.
- Un cambio que solo haga repetir más puede salir `mejora`. Se ve en «Repetidos», en la
  ficha de la medición y en «Por revisor».
- Un repetido se reconoce con los fragmentos de su etiqueta. Si la etiqueta es estrecha,
  el repetido vuelve a contar como falso: los fragmentos tienen que aceptar el defecto
  dicho con palabras, no solo con un nombre del código.
- En una corrida anterior, el escritorio enseña «—» en «Repetidos», no un cero.

## Alternativas descartadas

- **Contar cada repetido como acierto.** La precisión premiaría a quien dice lo mismo
  cinco veces.
- **Meterlos en el denominador de la precisión.** Mezcla otra vez inventar y repetir en
  un solo número, que es lo que se quería separar.
- **Fusionarlos en el grafo antes de medir.** Cambia lo que se publica
  ([ADR-0014](0014-criterio-de-merge-entre-personas.md)) y necesita su propia medida.
- **Recalcular las corridas guardadas.** Una corrida es la foto de lo que se midió
  ([ADR-0071](0071-corridas-del-gold-set.md)).
