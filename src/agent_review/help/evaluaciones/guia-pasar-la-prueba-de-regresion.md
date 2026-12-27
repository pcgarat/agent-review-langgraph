---
title: "Guía: pasar la prueba de regresión"
order: 110
kind: guia
summary: Una Repetición con «Fallar si falla un control» para comprobar que un cambio no rompe nada grave antes del commit.
---

La [prueba de regresión](glosario#prueba-de-regresion) es el control mínimo antes de dar un cambio por bueno: una repetición de todos los casos en la que no puede fallar ningún [control obligatorio](glosario#control-obligatorio). No gasta y tarda poco.

## Para qué sirve

Para comprobar que un cambio en el código, la guía o la configuración no hace que la review pierda un P0, publique un señuelo o deje trozos sin revisar.

## Antes de empezar

- Hace falta el rol de [operador](glosario#operador).
- No gasta: la repetición no llama al modelo.
- El código que se mide es el del servicio que mide (`eval-worker`), no el de tu ordenador. Si cambiaste código, el stack tiene que estar corriendo con ese cambio.

## Paso 1. Abre los casos de referencia

En la lista de mediciones, pulsa «Casos de referencia». Mira la columna «Grabaciones»: si alguna dice «desactualizada», ese caso saldrá no medible. Ver la [pantalla Casos de referencia](pantalla-casos-de-referencia).

## Paso 2. Elige Repetición con «Fallar si falla un control»

En el formulario «Medir»:

1. Modo **Repetición**.
2. En «Qué se mide», elige la configuración cuya referencia compruebas: el [grafo de producción](glosario#configuracion-grafo) o «Un revisor», la [de fábrica](glosario#configuracion-de-fabrica). Con «Un revisor», deja **Leer otros ficheros** y **Verificador** sin marcar. Un caso que aún no tiene su grabación del grafo sale sin grabación y no tumba la prueba.
3. Marca **Fallar si falla un control**.
4. En **Grabación**, deja «Grabación oficial».
5. No marques ningún caso: la línea gris debe decir «Todos los casos.».

## Paso 3. Pulsa Medir

No sale ningún diálogo de gasto: la repetición es gratis. Aparece el progreso: En cola, En marcha caso a caso y Terminada.

## Paso 4. Lee el resultado

Al terminar:

- «Medición ev-…» sin más: **la prueba de regresión pasa**.
- «Medición ev-… · salió con 1»: **la prueba de regresión falla**, falló algún control.
- «salió con 2»: algún caso no se pudo medir.

Pulsa «Abrir la medición». El aviso verde «Ningún control falla: la prueba de regresión pasaría.» lo confirma; el naranja lista los casos que fallan.

## Paso 5. Si falla, busca por qué

En la columna «Controles», pasa el ratón por cada etiqueta. En «Por qué se perdió», busca los «Señuelo publicado» y los demás motivos. Sigue la guía [diagnosticar una anotación](guia-diagnosticar-una-anotacion).

> [!NOTE]
> El resultado de la medición (Aprobada o Controles fallidos) es el mismo con la casilla marcada o sin ella. La casilla solo cambia el código con el que termina la medición, que es lo que haría fallar un CI.

## Qué hacer si…

- **Un caso sale «sin grabación», en gris.** No cuenta para la prueba de regresión: ese caso aún no tiene grabación.
- **Un caso sale No medible por la huella.** Cambiaste algo que altera lo que se pregunta al modelo o el propio caso. Hay que [regrabar](guia-regrabar-un-caso). Mientras, la prueba de regresión no puede pasar.
- **Varios casos salen No medible por la huella.** La repetición los mide todos y enseña cada uno: regrábalos antes de volver a pasar la prueba.
- **La medición sale Fallida.** Lee el recuadro rojo y la «Salida».

## Para profundizar

Es lo mismo que `make eval STRICT=1` en la consola. La medición corre `run_eval()` en el `eval-worker`; con `strict`, `_report()` devuelve 1 si `banco.gate_hits()` encuentra algún control fallido. Un caso no medible devuelve 2, después de medir los demás. Una medición hecha con una candidata no sirve de referencia para la prueba de regresión: el lanzamiento compara sus casos con la última repetición de la prueba con la grabación oficial (`latest_guardia_report()`; en el código, la prueba de regresión es la `guardia`).

## Ver también

- [Glosario: prueba de regresión](glosario#prueba-de-regresion)
- [Glosario: prueba de regresión estricta](glosario#prueba-de-regresion-estricta)
- [Glosario: control obligatorio](glosario#control-obligatorio)
- [Guía: leer una medición](guia-leer-una-medicion)
