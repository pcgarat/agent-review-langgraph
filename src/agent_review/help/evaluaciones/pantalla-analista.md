---
title: "Pantalla: analista"
order: 50
kind: pantalla
panel: analyst
summary: Las sesiones en las que Claude intenta mejorar la review, cómo se lanzan y cómo se lee su resultado.
---

El **analista** es Claude trabajando solo en mejorar la review. Parte de una medición, busca qué falla, cambia algo, lo mide y lo repite hasta que mejora o se le acaba el presupuesto. Hace lo mismo que harías tú con [los capítulos 3 a 6](operativa-normal).

Cada intento es una **sesión**. Si encuentra una mejora, otro proceso, el **juez**, la mide por su cuenta. Termina en un **PR**: una propuesta de cambio en GitHub que una persona lee y decide si acepta. De fábrica, el analista no cambia nada por su cuenta; se le puede [dar permiso](#que-se-aplique-solo).

Se abre con el botón **Analista** del menú Evaluaciones.

## Lanzar una sesión

1. Abre una medición terminada.
2. Pulsa **Mejorar con Claude**.
3. Elige los datos de la tabla, o déjalos como están.
4. Pulsa **Gastar y lanzar**. Se abre la sesión.

| Dato | Qué elegir |
|---|---|
| **Qué paso mejorar** | «Lo elige Claude», salvo que ya sepas [qué pieza tocar](mejorar-el-grafo) |
| **Tope de llamadas** | Cuántas preguntas puede hacer al modelo mientras mide. Al llegar al tope, se corta |
| **Tope de tiempo** | Cuántos minutos puede trabajar |
| **Gastado hoy** | No se elige: es lo que llevan gastado todas las sesiones de hoy y sus jueces, y su tope |

Los topes de la sesión parten del máximo permitido y solo se pueden bajar. El juez tiene su propio tope, que se ve antes de lanzar y se cambia en Configuración → Analista.

> [!WARNING]
> Una sesión cuesta dinero, y puede acabar sin encontrar nada.

Solo hay una sesión a la vez. Si ya hay una en marcha, el botón te ofrece abrirla. Si se ha gastado el tope del día, hay que esperar a mañana.

### Que salga sola {#que-salga-sola}

De fábrica, una sesión solo sale cuando alguien la lanza. En Configuración → Analista, **Cuándo sale solo** lo cambia:

| Opción | Cuándo sale |
|---|---|
| **Tras una medición que empeora** | Cuando en la última medición con casos del repositorio empeoran más casos de los que mejoran, comparado cada uno con su medida anterior |
| **Cada noche** | A la hora que elijas, en hora UTC. Si el servicio estaba parado, hasta seis horas después |

> [!WARNING]
> Publicar esa opción autoriza el gasto de todas las que salgan. No vuelve a preguntar.

Solo sale si lo que queda del tope del día alcanza para una sesión entera con su juez.

## La lista

Enseña las 50 sesiones más recientes, con quién las lanzó (o si salieron solas), cuándo, qué paso había que mejorar, el gasto y el resultado. Pulsa el identificador, `an-…`, para abrir una. Mientras hay una en marcha, la lista se actualiza sola.

| Estado | Qué pasa |
|---|---|
| **En cola** | Espera a que el analista esté libre |
| **Preparando** | Hace una copia del código |
| **Trabajando** | Claude busca, cambia y mide |
| **Comprobando** | Se revisa que el cambio no lleve contraseñas ni claves |
| **Lo mide el juez** | Claude ha acabado y el juez repite la medida. Puede tardar horas |
| **Abriendo el PR** | Se sube el cambio a GitHub |
| **PR abierto** | Terminó y hay una propuesta que revisar |
| **Sin mejora** | Terminó y nada de lo que probó mejoraba |
| **Fallida** | Se cortó. La ficha dice por qué |
| **Cancelada** | Alguien la paró |

## Mientras trabaja

La ficha enseña el gasto, el tiempo y los **pasos en directo**: lo que dice Claude, lo que hace y lo que le contesta cada orden. Puedes cerrar la pestaña; la sesión sigue.

Si se corta la conexión, sale un aviso y se conserva lo que ya se veía. No hay que hacer nada: vuelve a intentarlo solo.

**Cancelar** para la sesión en unos segundos. Se pierde lo que llevaba hecho, no se abre ningún PR y lo gastado no se recupera. Si ya estaba **abriendo el PR**, puede que quede abierto: no se aplica nada más, y la ficha lo enseña.

## El resultado

| Parte | Qué es |
|---|---|
| **Ver el PR** | La propuesta de cambio en GitHub |
| **El juez** | Si la mejora se confirma, con [su tabla](#el-juez) |
| **Lo que se ha aplicado solo** | Los ajustes publicados sin esperar a nadie, o [qué ha faltado](#que-se-aplique-solo). Solo sale si le has dado permiso |
| **Ajustes que propone** | Los valores de Configuración que cambia, para [llevarlos al borrador](#llevar-al-borrador) |
| **Resumen** | Qué ha cambiado y qué ha conseguido |
| **Lo que ha probado** | Cada idea y qué salió, también las que no funcionaron |
| **Informe de Claude** | La explicación larga, con sus tablas de antes y después |
| **Pasos** | Todo lo que hizo. Se guardan una semana |

> [!WARNING]
> Las cifras del informe las ha medido el propio Claude con los casos que puede ver y los valores de fábrica. Pueden no coincidir con las del juez. Las que valen son las del juez. Si no confirma la mejora, puede ser [una de las que engañan](saber-si-mejora#la-mejora-que-engana).

### La tabla del juez {#el-juez}

El juez pasa los mismos casos varias veces con la versión de antes y con la del cambio, y compara las medias. Las dos usan **lo que tienes publicado en Configuración**, así que responde a si el cambio mejora tu review de hoy. Primero mide los **casos vistos**, que Claude conoce. Solo si ahí mejora mide los **casos apartados**, que no conoce.

| Dice | Qué significa |
|---|---|
| **Mejora** | Mejora en los dos grupos. Es la única que confirma la propuesta |
| **Empeora** | Algo va claramente peor |
| **Sin diferencia clara** | Lo que cambia cabe en el margen de azar, o mejora una cosa a cambio de otra |
| **Faltan casos** | No hay con qué comparar, casi siempre porque no hay casos apartados |
| **No se pudo medir** | Alguna vuelta falló tres veces, o el tope no alcanzaba. Si el modelo no respondió, suele estar saturado: lanza otra sesión cuando no haya reviews ni mediciones en marcha |
| **Sin juzgar** | No llegó a medirse. El motivo sale debajo |

El PR se abre también cuando el juez no confirma la mejora: decide una persona. Lleva el veredicto y las cifras de los casos vistos. Las de los apartados solo están aquí, porque Claude podría leerlas en GitHub.

### Llevar los ajustes a Configuración {#llevar-al-borrador}

Si la propuesta cambia guías, modelos u otros ajustes, salen en una lista con el botón **Llevar al borrador**. El botón los pone en Configuración como cambios sin publicar, encima de lo que ya tuvieras a medias. Si va a cambiar un texto que has editado y no has publicado, te dice cuál y pregunta antes. No publica nada: revísalos allí y publícalos si te convencen.

Si el PR también cambia código, acéptalo antes. Los ajustes se midieron con ese código.

### Que se aplique solo {#que-se-aplique-solo}

En Configuración → Analista, **Qué puede aplicar solo** tiene tres niveles:

| Nivel | Los ajustes | El código |
|---|---|---|
| **Nada** (de fábrica) | Los llevas tú al borrador | Aceptas tú el PR |
| **Publica los ajustes** | Se publican solos | Aceptas tú el PR |
| **Publica los ajustes y acepta el PR** | Se publican solos | GitHub acepta el PR cuando pasan las comprobaciones |

Solo se aplica algo si se cumple todo esto:

- El juez dice **Mejora** en los casos vistos y en los apartados, y en ninguno se publican más trampas.
- Hay al menos cinco casos apartados.
- Ni el código ni la configuración han cambiado desde la medida. Si alguien publica entretanto otra guía, otro modelo u otro ajuste de la review, ya no es lo que midió el juez. Tampoco se pisa lo que haya publicado en el mismo ajuste.
- La propuesta cambia solo ajustes o solo código. Las dos cosas juntas las aplica una persona.
- No toca permisos, topes, dependencias ni nada que el juez no mida. El código que aprueba, arregla o publica lo acepta siempre una persona.
- Nadie ha cancelado la sesión.

Si falta algo, la ficha dice qué, y la propuesta se queda como siempre: un PR y unos ajustes para llevar al borrador.

**Deshacer** devuelve esos ajustes a su valor anterior y lo publica al momento. Lo que alguien haya publicado después en otros ajustes se conserva. Si alguien ha cambiado después los mismos, no deshace nada y te lo dice. No deshace un PR ya aceptado: eso se hace en GitHub.

### Si dice que la tiene que revisar una persona {#rama-protegida}

Sale cuando el cambio toca ficheros de los que depende el propio examen: los casos, la forma de puntuar o las comprobaciones automáticas. Una nota mejor ahí no demuestra nada, porque puede haber cambiado el examen y no la review. Lee esos ficheros con más cuidado que el resto.

## Si algo no sale

| Qué ves | Qué hacer |
|---|---|
| El botón **Mejorar con Claude** está apagado | Tu usuario no tiene el rol de operador. Puedes ver las sesiones, pero no lanzarlas ni cancelarlas |
| No aparece el botón | La medición aún no ha terminado |
| «Claude no puede partir de esta medición» | Solo mide casos que no están en el repositorio, como los apartados, y Claude no puede verlos. Abre otra medición, o lanza una desde Casos de prueba |
| **Fallida** porque no hay sesión de Claude | Un operador la guarda en Despliegue → Credenciales. Hasta entonces fallan todas, sin gastar nada |
| «Se ha gastado el tope de hoy» | Espera a mañana |
| **Sin juzgar** porque el juez no responde | El servicio del juez está parado: avisa a quien lleve el sistema. El PR se abre igual, con las cifras de Claude |
| No sale ninguna sesión sola | Mira **Cuándo sale solo** y lo que queda del tope del día en Configuración → Analista |
| **Fallida** porque falta el token de GitHub | Un operador lo pone en Despliegue → Arranque, **Token de GitHub del analista**, y pulsa **Arrancar el resto**. Allí se ven los cuatro últimos caracteres del que hay |
| **Sin juzgar** porque lo publicado ya tiene los ajustes | La propuesta coincide con tu configuración: no hay nada que cambiar |
| Se queda **En cola** | Puede que el servicio del analista esté parado: avisa a quien lleve el sistema |
| **Fallida** porque el analista se reinició | No se repite sola, para no gastar dos veces sin permiso. Vuelve a lanzarla |

> [!TECH]
> Claude sigue la skill `.agents/skills/afinar-grafo/` en una copia del repositorio, y su rama se llama `analista/an-…`. También se le puede pedir [desde la consola](mejorar-el-grafo#que-lo-haga-claude-code).
