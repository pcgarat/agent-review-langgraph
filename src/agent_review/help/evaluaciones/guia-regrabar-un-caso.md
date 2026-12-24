---
title: "Guía: regrabar un caso"
order: 130
kind: guia
summary: Grabar de nuevo un caso cuya huella ya no casa y medir la candidata antes de decidir.
---

Cuando cambia lo que se pregunta al modelo o el propio caso, la grabación vieja deja de valer: el replay sale inválido. Regrabar pregunta de nuevo al modelo y guarda sus respuestas como una [candidata](glosario#grabacion-candidata), que pruebas antes de meterla en el repositorio.

## Para qué sirve

- Un caso sale con la grabación «no casa» en la pantalla Gold set, o su replay sale inválido por la [huella](glosario#huella).
- Un caso nuevo aún no tiene grabación («sin grabación»).
- Quieres una grabación con herramientas (`recorded_tools.json`) que el caso no tiene.

## Antes de empezar

- Hace falta el rol de [operador](glosario#operador).
- **Gasta tokens**, como En vivo.
- La grabación **no entra en el repositorio**: queda como candidata en la base de datos.

## Paso 1. Elige Regrabar y el caso

En la [pantalla Gold set](pantalla-gold-set), formulario «Medir», elige **Regrabar** y marca el caso o los casos. Marca **Herramientas** si quieres la grabación con herramientas; **Verificador** las marca solas.

## Paso 2. Confirma el gasto

Pulsa **Medir**. Sale el diálogo «Regrabar: gasta tokens» con la estimación. Pulsa **Gastar y lanzar**.

## Paso 3. Espera a que termine

Al acabar, la tabla de casos se recarga y la columna «Candidatas» enseña una nueva por cada caso grabado: `gr-… · recorded.json · fecha`. También queda una corrida `live` con la medida de esa grabación.

## Paso 4. Abre la candidata

Pulsa la candidata. En su [pantalla](pantalla-candidata) comprueba:

- Que no dice «el caso cambió desde que se grabó».
- Las **Llamadas**, frente a las de la versionada.
- La diferencia con la versionada, si la hay.

## Paso 5. Mídela en replay

Pulsa **Usar en replay**. No gasta. Al terminar, abre la corrida: lleva la etiqueta «con la candidata …». Mira su recall y sus compuertas. Puedes compararla con el último replay `base` usando «Comparar con…».

> [!TIP]
> También puedes medirla desde el formulario: modo Replay y, en **Grabación**, elige la candidata.

## Paso 6. Decide

- Si te convence, [promuévela](guia-promover-una-candidata).
- Si no, déjala: una candidata sin promover no afecta a nada.

## Qué hacer si…

- **«las grabaciones candidatas viven en Postgres y la base no responde».** La base de datos no contesta y la grabación no se puede guardar; por eso no se llega a llamar al modelo.
- **No aparece la candidata.** Pulsa «Recargar» en la pantalla Gold set. Si arriba sale «La base no responde», no se ven las candidatas.
- **«Usar en replay» está desactivado.** El caso cambió después de grabar. Graba otra.

## Para profundizar

Desde la consola, `make eval RECORD=1` escribe `recorded.json` directamente en el caso. Desde el escritorio, la API fija el destino `candidate`: `run_eval()` guarda cada grabación en la tabla `eval_recordings` con su huella, su configuración y su modelo, y la ata a la corrida que la grabó (`_keep_recording()`, `attach_run()`). La corrida guarda `recorded_to: candidata`. Un replay con candidata guarda `recording: candidata:<id>` (ADR-0078, «El gold set se opera desde el escritorio»; ADR-0017, «Replay determinista con fingerprint para medir la review»).

## Ver también

- [Pantalla: candidata](pantalla-candidata)
- [Guía: promover una candidata](guia-promover-una-candidata)
- [Glosario: huella](glosario#huella)
- [Glosario: regrabar](glosario#modo-grabar)
