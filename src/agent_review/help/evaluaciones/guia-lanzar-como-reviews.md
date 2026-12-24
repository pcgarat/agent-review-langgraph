---
title: "Guía: lanzar como reviews"
order: 170
kind: guia
summary: Pasar todos los casos por la review completa del despliegue y leer sus fichas.
---

[Lanzar como reviews](glosario#lanzar-como-reviews) trata cada caso del gold set como si fuera un PR real: pasa por la review completa, con las personas, el orquestador y los diales que tenga publicados el despliegue. Cada caso deja su ficha, con todo lo que hizo cada nodo.

## Para qué sirve

- Para diagnosticar: ver qué texto publicó la review en un caso y qué hizo cada nodo.
- Para probar la configuración publicada sobre casos con respuesta conocida.

No sirve para comparar con la base: su número no es el de Medir.

## Antes de empezar

- Hace falta el rol de [operador](glosario#operador).
- **Gasta tokens**: es una review entera por caso, con todas sus llamadas.
- Lanza **todos** los casos. No hace caso del modo, de las casillas ni de los casos marcados del formulario.
- No publica nada en ningún PR, no avisa a nadie y no propone arreglos.

## Paso 1. Pulsa Lanzar como reviews

En la [pantalla Gold set](pantalla-gold-set), debajo del formulario.

## Paso 2. Confirma

Sale el diálogo «Lanzar el gold set como reviews» con la estimación: al menos una llamada por caso. En la práctica son más: una por persona y lote, más el verificador y el orquestador. Pulsa **Gastar y lanzar**.

## Paso 3. Mira las fichas

Se abren pestañas con las fichas de los casos, con nombres como `goldset/m-pedido:3:head:gold-…`, y sale el aviso «Gold set encolado como reviews». Cada ficha se va llenando mientras su review avanza, como cualquier otra review.

## Paso 4. Abre la corrida

En la lista de corridas, pulsa «Recargar»: hay una nueva `muestra`. Mientras queden reviews en marcha dice `abierta`. Al terminar todas, sale `muestra`.

En su ficha:

- La configuración de cada fila es `publicada`.
- La columna **Veredicto** compara cada caso con su último replay de la guardia.
- La columna **Ficha** tiene «Abrir» para ir a la review de cada caso.
- Las causas `puerta` y `roster` solo pueden salir aquí.

## Qué hacer si…

- **La corrida se queda `abierta` mucho rato.** Alguna review sigue en la cola o se paró. Ábrela desde la columna «Ficha» o desde la sección Reviews.
- **Un caso no tiene veredicto.** Aún no hay un replay válido de la guardia para ese caso con la grabación versionada.
- **Sale «No hay casos en el gold set».** El servicio no ve `tests/eval/gold/`.

## Para profundizar

Es `POST /api/goldset/launch`. `goldset.launch_cases()` abre una corrida `muestra` (orden `launch`, origen `escritorio`, configuración `publicada`) y encola cada caso como una review del motor `llm`, aunque el despliegue tenga `claude` en su dial. El worker lee el diff y los árboles del caso, no el VCS. Al terminar cada review, `eval_score` puntúa los hallazgos de `merged`, calcula compuertas y causas (con las personas declinadas y el roster), compara con `latest_guardia_report()` y cierra la celda. La corrida se cierra con la última (ADR-0064, «El gold set se lanza desde el escritorio como reviews»; ADR-0071, «Una medición del gold set es una corrida»).

## Ver también

- [Glosario: muestra](glosario#conclusion-muestra)
- [Glosario: ficha](glosario#ficha)
- [Guía: diagnosticar una etiqueta](guia-diagnosticar-una-etiqueta)
- [Pantalla: corrida](pantalla-corrida)
