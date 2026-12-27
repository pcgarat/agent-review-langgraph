---
title: 7. Aplicar el cambio
order: 150
kind: guia
summary: Llevar una mejora a las reviews de verdad y dejar las evaluaciones al día.
---

Has probado un cambio y mejora de verdad. Faltan dos cosas distintas, y es fácil olvidar una:

1. **Que lo usen las reviews de verdad.** Se hace en Configuración.
2. **Que las evaluaciones lo tengan en cuenta.** Se hace en el repositorio, cambiando el valor de fábrica.

Si solo haces la primera, las reviews mejoran, pero «Medir» seguirá midiendo lo de antes. Si solo haces la segunda, sube la nota pero nadie lo nota en sus reviews.

## Paso 1. Publicarlo para las reviews de verdad

Hace falta el rol de operador. En **Configuración**:

| Lo que has probado | Dónde se cambia |
|---|---|
| Quitar un revisor | Nodos: apaga ese revisor |
| Otra guía para un revisor | Nodos: campo «Guía» del revisor |
| Otro modelo para un paso | Nodos: selector de modelo del paso |
| Verificar más o menos comentarios | Verificador: «Hallazgos que se verifican» |
| Exigir verificación a más o menos gravedades, o qué hacer con lo no confirmado | Alcance y autonomía: la política |
| Cuántos bloques caben en el comentario | No se puede desde Configuración: es un cambio de código |
| La guía del verificador | No tiene editor en Nodos: pide ayuda a alguien del equipo |

Después, pulsa **Publicar**. Las reviews que empiecen a partir de ese momento usan lo nuevo.

> [!WARNING]
> Publicar afecta a las reviews de todo el mundo. Apunta el valor que había antes, por si tienes que volver atrás.

## Paso 2. Que las evaluaciones lo midan

El valor de fábrica está en el código, así que esto es un cambio en el repositorio, con su revisión, como cualquier otro.

> [!NOTE]
> La guía de fábrica de casi todos los revisores no se edita: viene de una copia de otra herramienta. Si tu mejora es la guía de un revisor, se queda solo en Configuración. Guarda tu fichero de propuesta: es la forma de volver a medirla.

Con el valor de fábrica cambiado y [el servicio que mide actualizado](operativa-normal#6-haz-el-cambio-de-verdad-en-una-rama), mide otra vez con grabación:

- **Si has cambiado un modelo**, ve al paso 3 diga lo que diga la medición. La nota saldrá idéntica porque usa las respuestas del modelo anterior.
- **Si algún caso sale «No se pudo medir»**, su grabación ha caducado: el grafo ha hecho una pregunta que no estaba grabada. Pasa siempre al cambiar una guía o al quitar o añadir un revisor. Sigue con el paso 3.
- **Si todos los casos tienen nota**, las grabaciones siguen valiendo: pasa al paso 4.

La lista completa está en [cuándo grabar](operativa-normal#cuando-grabar).

## Paso 3. Renovar las grabaciones caducadas

Cuesta dinero, una vez.

1. En **Casos de prueba**, elige **Grabar de nuevo** y **Grafo entero**. Marca los casos que no se pudieron medir, o ninguno para grabarlos todos. Con un modelo nuevo, todos.
2. Pulsa **Medir**, lee la estimación y confirma con **Gastar y lanzar**.
3. Al terminar, cada caso tiene una **grabación provisional** nueva (`gr-…`). Todavía no la usa nadie más.
4. Ábrela y pulsa **Medir con esta grabación**. Es gratis. Compara el resultado con el que esperabas.
5. Si es bueno, hazla oficial.

> [!TIP]
> No regrabes hasta que salga un número bonito. Cada grabación es una tirada distinta: quedarse con la mejor es engañarse. Si el resultado te sorprende, busca por qué.

### Hacerla oficial

El escritorio no escribe en el repositorio, así que este paso es de consola. La pantalla de la grabación te da el comando listo para copiar:

```
make eval-promover CANDIDATA=gr-1a2b3c4d
git diff tests/eval/gold/
```

El primero la guarda en su caso; el segundo te enseña qué ha cambiado, que debe ser solo ese fichero. Haz el commit y ya es la oficial.

Las variantes gratis usan su propia grabación, la completa. Si también ha caducado, se renueva con `make eval-completa` (cuesta dinero y no pide confirmación) y se hace oficial igual.

## Paso 4. Comprobar que no has roto nada

Es la **prueba de regresión**: medir otra vez y ver que no aparece ningún error grave nuevo.

1. En **Casos de prueba**: **Con grabación**, **Grafo entero**, sin marcar casos.
2. Pulsa **Medir** y abre la medición.
3. Compárala con tu punto de partida: no debe haber ningún «Empeora».

Fíjate en los errores **nuevos**. Mientras la review siga cayendo en trampas, el aviso naranja «la prueba de regresión no pasaría» saldrá siempre; lo que importa es no sumar ninguno.

La casilla **Terminar con error si hay errores graves** no cambia la nota. Sirve para que un proceso automático se entere de que ha ido mal. En la consola es `make eval STRICT=1`.

## Paso 5. Volver a empezar

Esta última medición es tu nuevo punto de partida. Vuelve a [la operativa normal](operativa-normal) y elige el siguiente problema.
