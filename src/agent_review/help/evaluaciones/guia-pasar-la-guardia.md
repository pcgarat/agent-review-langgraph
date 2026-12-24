---
title: "Guía: pasar la guardia"
order: 110
kind: guia
summary: Un Replay con «Estricta» para comprobar que un cambio no rompe nada grave antes del commit.
---

La [guardia](glosario#guardia) es el control mínimo antes de dar un cambio por bueno: un replay de todos los casos en el que no puede saltar ninguna [compuerta](glosario#compuerta). No gasta y tarda poco.

## Para qué sirve

Para comprobar que un cambio en el código, la guía o la configuración no hace que la review pierda un P0, publique una trampa o deje trozos sin revisar.

## Antes de empezar

- Hace falta el rol de [operador](glosario#operador).
- No gasta: el replay no llama al modelo.
- El código que se mide es el del servicio que mide (`eval-worker`), no el de tu ordenador. Si cambiaste código, el stack tiene que estar corriendo con ese cambio.

## Paso 1. Abre el gold set

En la lista de corridas, pulsa «Gold set». Mira la columna «Grabaciones»: si alguna dice «no casa», ese caso saldrá inválido. Ver la [pantalla Gold set](pantalla-gold-set).

## Paso 2. Elige Replay con Estricta

En el formulario «Medir»:

1. Modo **Replay**.
2. Deja **Herramientas** y **Verificador** sin marcar: la guardia es la configuración de [fábrica](glosario#configuracion-fabrica).
3. Marca **Estricta (las compuertas cuentan como fallo)**.
4. En **Grabación**, deja «Grabación versionada».
5. No marques ningún caso: la línea gris debe decir «Todos los casos.».

## Paso 3. Pulsa Medir

No sale ningún diálogo de gasto: el replay es gratis. Aparece el progreso: `en cola`, `corriendo` caso a caso y `hecho`.

## Paso 4. Lee el resultado

Al terminar:

- «Corrida ev-…» sin más: **la guardia pasa**.
- «Corrida ev-… · salió con 1»: **la guardia falla**, saltó alguna compuerta.
- «salió con 2»: algún caso no se pudo medir.

Pulsa «Abrir la corrida». El aviso verde «Ninguna compuerta salta: la guardia estricta pasa.» lo confirma; el naranja lista los casos que fallan.

## Paso 5. Si falla, busca por qué

En la columna «Compuertas», pasa el ratón por cada etiqueta. En «Causas», busca las `: trampa` y las demás. Sigue la guía [diagnosticar una etiqueta](guia-diagnosticar-una-etiqueta).

> [!NOTE]
> La conclusión de la corrida (`base` o `compuertas`) es la misma con Estricta o sin ella. Estricta solo cambia el código con el que termina el trabajo, que es lo que haría fallar un CI.

## Qué hacer si…

- **Un caso sale `invalida` con «sin grabación».** No cuenta para la guardia: ese caso aún no tiene grabación.
- **Un caso sale `invalida` por la huella.** Cambiaste algo que altera lo que se pregunta al modelo o el propio caso. Hay que [regrabar](guia-regrabar-un-caso). Mientras, la guardia no puede pasar.
- **La corrida tiene menos filas que casos.** El primer caso con la huella rota corta el replay.
- **El trabajo sale `fallido`.** Lee el recuadro rojo y la «Salida».

## Para profundizar

Es lo mismo que `make eval STRICT=1` en la consola. El trabajo corre `run_eval()` en el `eval-worker`; con `strict`, `_report()` devuelve 1 si `banco.gate_hits()` encuentra alguna compuerta. Una medida inválida devuelve 2. Una corrida hecha con una candidata no cuenta como base de la guardia: el lanzamiento compara sus casos con el último replay de la guardia con la grabación versionada (`latest_guardia_report()`).

## Ver también

- [Glosario: guardia](glosario#guardia)
- [Glosario: guardia estricta](glosario#guardia-estricta)
- [Glosario: compuerta](glosario#compuerta)
- [Guía: leer una corrida](guia-leer-una-corrida)
