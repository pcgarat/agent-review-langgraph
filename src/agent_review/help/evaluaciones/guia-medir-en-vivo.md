---
title: "Guía: medir en vivo"
order: 120
kind: guia
summary: Medir contra el modelo real sin grabar, y entender la estimación de gasto.
---

[En vivo](glosario#modo-en-vivo) mide la review preguntando al modelo de verdad, sin guardar sus respuestas. Te dice cómo se porta el modelo hoy sin tocar ninguna grabación.

## Para qué sirve

- Para ver si un modelo nuevo, o el mismo con otra configuración, encuentra lo mismo que la grabación.
- Para medir algo que la repetición no puede, porque la grabación está desactualizada y aún no quieres regrabar.

## Antes de empezar

- Hace falta el rol de [operador](glosario#operador).
- **Gasta tokens.** Cada caso es al menos una llamada al modelo por lote.
- Tarda bastante más que una repetición: depende del modelo y del número de casos.
- El resultado puede variar entre dos medidas iguales: el modelo no responde siempre lo mismo.

## Paso 1. Elige En vivo

En la [pantalla Casos de referencia](pantalla-casos-de-referencia), formulario «Medir», elige **En vivo** y, en «Qué se mide», el **Grafo de producción** o **Un revisor**. Con «Un revisor», marca **Leer otros ficheros** o **Verificador** si los quieres probar. El grafo hace muchas más llamadas: mira la estimación antes de confirmar.

## Paso 2. Elige los casos

Para empezar barato, marca uno o dos casos pequeños (`s-…`). Sin ninguno marcado se miden todos. La línea gris lo confirma.

## Paso 3. Pulsa Medir y lee la estimación

Sale un diálogo «En vivo: gasta tokens» con la [estimación de gasto](glosario#estimacion-de-gasto), por ejemplo:

> Al menos 3 llamadas al modelo en 2 casos, y hasta 10 más del verificador.

- «Al menos» porque un lote que el modelo no cierra se parte y cuesta otra llamada; leyendo otros ficheros, cada lote puede ser varias.
- «hasta N más del verificador» solo sale con el verificador: juzga como mucho cinco hallazgos por caso.

Pulsa **Gastar y lanzar** para seguir, o **Cancelar**.

> [!WARNING]
> Hasta que no pulsas «Gastar y lanzar» no se gasta nada. Después, la medición no se puede cancelar desde el escritorio.

## Paso 4. Espera y abre la medición

El progreso dice por qué caso va. Al terminar, «Abrir la medición». Su modo es En vivo.

## Paso 5. Compárala

Para saber si es mejor o peor que la referencia, usa «Comparar con…» y elige la última Repetición Aprobada. Ver [comparar mediciones](guia-comparar-mediciones).

## Qué hacer si…

- **La medición falla con «El rol 'correctness' no tiene modelo en el registro».** Falta publicar el modelo del rol en Configuración.
- **Sale Fallida a mitad.** Una medida en vivo que no se puede completar no deja medición: lee la «Salida».
- **Los números bailan entre dos medidas iguales.** Es normal en vivo. Para decidir, compara varias o regraba y usa la repetición.

## Para profundizar

Es `make eval LIVE=1`. La API calcula la estimación con `eval_jobs.estimate()`, que cuenta los lotes de cada caso con la misma partición que el grafo (`_planned_batches()`), sin llamar al modelo. Sin `confirm: true` responde `409` y no encola. El modelo sale del registro de modelos (`ModelRegistry`), no del dial `llm_reviewer_enabled`. La medición se guarda con modo `live` y origen `escritorio`.

## Ver también

- [Glosario: en vivo](glosario#modo-en-vivo)
- [Glosario: estimación de gasto](glosario#estimacion-de-gasto)
- [Guía: regrabar un caso](guia-regrabar-un-caso)
- [Guía: comparar mediciones](guia-comparar-mediciones)
