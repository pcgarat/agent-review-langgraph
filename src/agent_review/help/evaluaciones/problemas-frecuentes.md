---
title: 10. Problemas
order: 170
kind: guia
summary: Mensajes que pueden salir, qué significan y qué hacer.
---

## He publicado un cambio y la nota no se mueve

Es lo normal. «Medir» usa los valores de fábrica, no lo publicado en Configuración. Mira cómo [probar un cambio](probar-un-cambio) y cómo [aplicarlo](aplicar-el-cambio).

## He cambiado el modelo y la nota es exactamente la misma

La medición con grabación usa las respuestas del modelo anterior y no avisa. Para probar un modelo usa el [examen de un paso](probar-un-cambio#examen-de-un-paso); si ya lo has cambiado de fábrica, [renueva las grabaciones](aplicar-el-cambio#paso-3-renovar-las-grabaciones-caducadas).

## He cambiado el código y «Medir» no lo nota

El escritorio mide el código instalado, no el de tu carpeta. Mira cómo [actualizar el servicio que mide](operativa-normal#6-haz-el-cambio-de-verdad-en-una-rama) y comprueba en la ficha que la versión del código ha cambiado.

## Un caso sale «No se pudo medir»

No es un cero: no hay nota. Pasa el ratón por la etiqueta roja para ver el motivo. Los habituales:

| Motivo | Qué hacer |
|---|---|
| La grabación ha caducado: el caso o lo que se pregunta al modelo cambió desde que se grabó | [Renueva la grabación](aplicar-el-cambio#paso-3-renovar-las-grabaciones-caducadas) |
| Una parte se quedó sin revisar porque falló la llamada al modelo | Repite la medida |
| La guía no es la que esperaba la medición | Alguien cambió la guía de fábrica: renueva la grabación |

Los demás casos sí se miden, pero basta uno así para que la medición entera diga «No se pudo medir».

## Un caso sale «sin grabación», en gris

Nadie ha grabado aún ese caso para lo que has pedido medir. No es un error y no cuenta en contra. Pasa siempre con «Entero o por grupos» y con «Leer otros ficheros», porque hoy ningún caso tiene esas grabaciones. Para «Leer otros ficheros» puedes hacerla con **Grabar de nuevo**; la de «Entero o por grupos» no se puede grabar desde el escritorio.

## El verificador no aparece como casilla

Las casillas «Leer otros ficheros» y «Verificador» solo salen con **Un solo revisor**. El grafo entero ya incluye el verificador.

## La medición se queda «En cola»

Las mediciones se hacen de una en una. Si no hay otra en marcha y sigue ahí, puede que el servicio que las hace esté parado: avisa a quien lleve el sistema.

## Sale «Fallida»

Lee el recuadro rojo y despliega **Salida**, que es lo que habría salido por la consola. Dos mensajes habituales:

- **«El rol 'correctness' no tiene modelo en el registro».** Falta elegir su modelo en Configuración.
- **Habla de que se reinició el servicio.** La medición se cortó a medias. No se repite sola, para no gastar dos veces sin permiso: vuelve a lanzarla.

## No puedo cancelar una medición

Desde el escritorio no se puede. Si estás probando con el modelo real, empieza por uno o dos casos pequeños.

## No veo el formulario «Medir»

Tu usuario no tiene el rol de operador. Puedes leerlo todo, pero no lanzar nada.

## No veo mi medición en la lista

Pulsa **Recargar**: la lista no se actualiza sola. Enseña las 100 más recientes.

## Repito la medida con el modelo real y sale otra cosa

Es normal: el modelo no contesta dos veces igual. Lee [el azar](saber-si-mejora#1-el-azar).

## «La base de datos no responde»

Las mediciones y las grabaciones provisionales se guardan ahí. Las grabaciones oficiales se siguen viendo porque están en el repositorio. Avisa a quien lleve el sistema.

## No me deja hacer oficial una grabación

| Mensaje | Qué hacer |
|---|---|
| Pide `CANDIDATA=gr-...` | Falta el nombre de la grabación en el comando |
| No existe la candidata | Revisa el nombre |
| Ya se promovió | Ya es oficial: no hay nada que hacer |
| El caso cambió desde que se grabó | Ha caducado. Graba otra |
| No se puede medir en el caso tal como está | La grabación no se reproduce con el código de hoy. El motivo dice por qué: lo normal es que se grabara con un prompt viejo. Si también avisa de `make up`, empieza por ahí; si no, graba otra |
| Lleva otro código que la rama: haz `make up` | El servicio que mide va atrasado. Actualízalo con `make up` y vuelve a intentarlo |
| El gold set no se puede escribir desde aquí | Esta instalación no trabaja sobre el repositorio. Hazlo por consola |
| Git no tiene `user.name` y `user.email` | Falta configurar tu identidad de git en el equipo |
| Hay un merge, un rebase, un cherry-pick o un revert a medias, o conflictos sin resolver | Termínalo y vuelve a intentarlo |
| Hay otro git en marcha, o quedó `.git/index.lock` | Espera a que acabe. Si no hay ninguno en marcha, borra ese fichero |
| `commit.gpgsign` está activo y aquí no se puede firmar | El repositorio pide commits firmados y el servicio no tiene tu clave. Hazlo por consola |
| La base no responde | No ha cambiado nada: inténtalo más tarde |
| El fichero ya está en el caso, pero el commit no se hizo | Ya está guardada: haz tú el commit |
| No se sabe si el commit se hizo | Tardó demasiado en contestar. Míralo con `git log` y, si no está, haz tú el commit |

## Una medición antigua usa otras palabras

El detalle de los errores se guarda con el texto del día en que se midió. Hasta el 27 de diciembre de 2026, a las trampas se las llamaba «señuelos», y la columna «Qué falló y por qué» era «Por qué se perdió». Las mediciones de antes del 24 de diciembre pueden tener además menos filas que casos.
