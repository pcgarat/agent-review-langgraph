---
title: "Guía: regrabar un caso"
order: 130
kind: guia
summary: Grabar de nuevo un caso cuya grabación está desactualizada y medir la candidata antes de decidir.
---

Cuando cambia lo que se pregunta al modelo o el propio caso, la grabación vieja deja de valer: la repetición sale no medible. Regrabar pregunta de nuevo al modelo y guarda sus respuestas como una [candidata](glosario#grabacion-candidata), que pruebas antes de meterla en el repositorio.

## Para qué sirve

- Un caso sale con la grabación «desactualizada» en la pantalla Casos de referencia, o su repetición sale no medible por la [huella](glosario#huella).
- Un caso nuevo aún no tiene grabación («sin grabación»).
- Quieres una grabación leyendo otros ficheros (`recorded_tools.json`) que el caso no tiene.

## Antes de empezar

- Hace falta el rol de [operador](glosario#operador).
- **Gasta tokens**, como En vivo.
- La grabación **no entra en el repositorio**: queda como candidata en la base de datos.

## Paso 1. Elige Regrabar y el caso

En la [pantalla Casos de referencia](pantalla-casos-de-referencia), formulario «Medir», elige **Regrabar** y marca el caso o los casos. En «Qué se mide», el **Grafo de producción** deja una candidata `recorded_grafo.json`. Con **Un revisor**, marca **Leer otros ficheros** si quieres la grabación con lectura de otros ficheros; **Verificador** la marca sola.

## Paso 2. Confirma el gasto

Pulsa **Medir**. Sale el diálogo «Regrabar: gasta tokens» con la estimación. Pulsa **Gastar y lanzar**.

## Paso 3. Espera a que termine

Al acabar, la tabla de casos se recarga y la columna «Candidatas» enseña una nueva por cada caso grabado: `gr-… · recorded.json · fecha`. También queda una medición En vivo con la medida de esa grabación.

## Paso 4. Abre la candidata

Pulsa la candidata. En su [pantalla](pantalla-candidata) comprueba:

- Que no dice «el caso cambió desde que se grabó».
- Las **Llamadas**, frente a las de la oficial.
- La diferencia con la oficial, si la hay.

## Paso 5. Mídela en una repetición

Pulsa **Usar en una repetición**. No gasta. Al terminar, abre la medición: lleva la etiqueta «con la candidata …». Mira sus encontrados y sus controles. Puedes compararla con la última Repetición Aprobada usando «Comparar con…».

> [!TIP]
> También puedes medirla desde el formulario: modo Repetición y, en **Grabación**, elige la candidata.

## Paso 6. Decide

- Si te convence, [hazla oficial](guia-hacer-oficial-una-candidata).
- Si no, déjala: una candidata que no es oficial no afecta a nada.

## Qué hacer si…

- **«las grabaciones candidatas viven en Postgres y la base no responde».** La base de datos no contesta y la grabación no se puede guardar; por eso no se llega a llamar al modelo.
- **No aparece la candidata.** Pulsa «Recargar» en la pantalla Casos de referencia. Si arriba sale «La base no responde», no se ven las candidatas.
- **«Usar en una repetición» está desactivado.** El caso cambió después de grabar. Graba otra.

## Para profundizar

Desde la consola, `make eval RECORD=1` escribe `recorded_grafo.json` directamente en el caso (`recorded.json` con `CONFIG=correctness`). Desde el escritorio, la API fija el destino `candidate`: `run_eval()` guarda cada grabación en la tabla `eval_recordings` con su huella, su configuración y su modelo, y la ata a la medición que la grabó (`_keep_recording()`, `attach_run()`). La medición guarda `recorded_to: candidata`. Una repetición con candidata guarda `recording: candidata:<id>` (ADR-0078, «El gold set se opera desde el escritorio»; ADR-0017, «Replay determinista con fingerprint para medir la review»).

## Ver también

- [Pantalla: candidata](pantalla-candidata)
- [Guía: hacer oficial una candidata](guia-hacer-oficial-una-candidata)
- [Glosario: huella](glosario#huella)
- [Glosario: regrabar](glosario#modo-regrabar)
