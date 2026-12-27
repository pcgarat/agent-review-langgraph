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

Hace falta el rol de operador. En la pantalla de la grabación:

1. Mira la **Diferencia con la oficial**.
2. Pulsa **Hacerla oficial** y confirma. Se guarda en su caso y se hace el commit de ese solo fichero, en la rama en la que esté el repositorio. Tus otros cambios sin commit no entran.
3. Lee el resultado: dice qué commit se ha hecho. Si la grabación ya estaba igual en la rama, dice que no hay commit nuevo.

Ya es la oficial en tu rama. Para que la tenga el resto del equipo falta [subir la rama](#subir-la-rama).

También se puede por consola. La pantalla te da el comando listo para copiar, que guarda el fichero pero no hace el commit:

```
make eval-promover CANDIDATA=gr-1a2b3c4d
git diff tests/eval/gold/
```

### Subir la rama

En **Casos de prueba**, pulsa **Subir la rama**. Te enseña los commits y los ficheros que saldrían; nada se sube hasta que confirmas.

> [!WARNING]
> Sube **todos** los commits de la rama que aún no están en el remoto, no solo el de la grabación. Lee la lista antes de confirmar.

Nunca fuerza el envío. Si la rama va por detrás del remoto, o no está el agente SSH, no deja subir y dice por qué. Si la rama cambia mientras lees la lista, tampoco sube: vuelve a abrirla.

> [!TECH]
> El commit y el `git push` los hace el servicio `stack-status`, con la identidad de git y el agente SSH de tu equipo (ADR-0082).

### La grabación completa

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
