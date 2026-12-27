---
title: 3. La operativa normal
order: 115
kind: guia
summary: Una vuelta completa para afinar el grafo, y cuándo grabar, hacer oficial una grabación o crear algo nuevo.
---

Este capítulo es el guion de trabajo: qué se hace, en qué orden y cuándo toca cada cosa. Los demás capítulos explican cada paso a fondo.

## La idea en cuatro frases

1. Se mide gratis, se elige **un** problema y se prueba **un** cambio.
2. Casi todas las vueltas acaban en «esto no mejora». Es normal, y sale barato porque aún no has grabado nada.
3. **Se graba al final, una sola vez, cuando ya has decidido quedarte el cambio.** Nunca para ver si sale mejor.
4. El cambio y sus grabaciones entran juntos en el repositorio.

## Antes de la primera vuelta

Esto se comprueba una vez:

- [ ] Tienes el rol de operador, el repositorio en tu equipo y una consola abierta en su carpeta.
- [ ] El sistema está en marcha.
- [ ] Una medición **Con grabación** y **Grafo entero** pone nota a todos los casos. Si alguno sale «No se pudo medir», arréglalo antes de empezar: [renueva su grabación](aplicar-el-cambio#paso-3-renovar-las-grabaciones-caducadas).
- [ ] `make eval-barrido` da resultados en todos los casos.
- [ ] Si vas a hacer pruebas de pago, tienes la clave del modelo (`LLM_API_KEY`).

## Una vuelta completa

| Paso | Qué haces | ¿Se paga? | ¿Grabas? |
|---|---|---|---|
| 1. Punto de partida | Medir con grabación | No | No |
| 2. Elegir un problema | Leer la medición | No | No |
| 3. ¿Los casos sirven? | Comprobar que hay fallos de esa clase | No | Solo si creas un caso |
| 4. Probar | La prueba más barata que responda | Depende | No |
| 5. Decidir | Seguir o descartar | No | No |
| 6. Cambiar el valor de fábrica | En una rama del repositorio | No | No |
| 7. Renovar grabaciones | Solo si han caducado | Sí | **Sí, aquí** |
| 8. Comprobar | Prueba de regresión y casos apartados | No | No |
| 9. Entregar y publicar | Revisión, instalación y Configuración | No | No |

### 1. Toma el punto de partida

Pulsa **Medir** con el formulario como viene. Apunta el identificador de la medición (`ev-…`): al final compararás con ella.

### 2. Elige un problema

Uno solo, y con nombre: «en `m-pedido` cae en la trampa `franquicia-solo-local`». La columna «Qué falló y por qué» dice en qué paso se torció, y el [capítulo 4](mejorar-el-grafo) lo traduce a la pieza que hay que tocar.

Escribe en una frase qué crees que pasa. Por ejemplo: «el verificador da por buenas las trampas porque no busca si el código explica que es a propósito».

### 3. Comprueba que los casos pueden darte la respuesta

En «Por revisor», mira la **Fiabilidad** del revisor que vas a tocar:

- **Datos suficientes:** adelante.
- **Pocos datos** o **Sin datos:** el examen no puede decir si has mejorado. Primero [crea casos](crear-un-caso) con fallos de los suyos y vuelve al paso 1.

Si vas a tocar el verificador, el orquestador o cuánto se publica, este límite no se aplica.

### 4. Prueba, sin cambiar todavía nada de verdad

| Tu cambio | Cómo lo pruebas | ¿Se paga? |
|---|---|---|
| Quitar o añadir un revisor, verificar o publicar más o menos | `make eval-barrido` | No |
| Una guía o un modelo | Un fichero de propuesta y `make eval-examen` | Sí |
| Cómo se reparte el código | Una rama y `make eval LIVE=1` | Sí, lo más caro |

Los detalles están en el [capítulo 5](probar-un-cambio). En las pruebas de pago, empieza por un caso y pasa a todos solo si promete.

### 5. Decide

- **Mejora de verdad:** repasa [los cuatro engaños](saber-si-mejora#los-cuatro-enganos) y sigue.
- **No mejora, o no está claro:** apunta qué probaste y vuelve al paso 2. No has tocado ni grabado nada, así que no hay nada que deshacer.

### 6. Haz el cambio de verdad, en una rama

Hasta ahora era una prueba. Ahora cambias el valor de fábrica en el código, en una rama del repositorio, y haces que **el servicio que mide** use esa rama:

```
docker compose --profile stack up -d --build --no-deps eval-worker
```

Solo se actualiza ese servicio: las reviews de verdad siguen con la versión de antes. A partir de aquí, lo que midas y grabes en el escritorio usa tu cambio. Para confirmarlo, mide y mira la versión del código (`sha256:…`) en la ficha: tiene que ser distinta de la del paso 1.

> [!NOTE]
> Hay una excepción: la guía de casi todos los revisores no se edita en el código. En ese caso guarda tu fichero de propuesta en el repositorio, sáltate los pasos 6, 7 y 8 y publícala en Configuración. No tienes que grabar nada.

### 7. Renueva las grabaciones, si han caducado

La tabla de [cuándo grabar](#cuando-grabar) dice si toca. Si no toca, pasa al paso 8. Si toca:

1. En **Casos de prueba**, elige **Grabar de nuevo** y **Grafo entero**, marca los casos afectados y confirma el gasto.
2. Abre cada grabación provisional y pulsa **Medir con esta grabación**.
3. Si entiendes el resultado, [hazla oficial](#cuando-hacer-oficial-una-grabacion-provisional) con el botón de su pantalla.

La grabación completa, la que usan las pruebas del paso 4, es otra y se renueva por consola. También se paga, sin pedir confirmación:

```
make eval-completa
```

Deja una provisional por caso, que se hace oficial igual.

### 8. Comprueba

1. Mide todos los casos con grabación y **compara con la medición del paso 1**. Todos deben tener nota, ninguno debería salir «Empeora» y no debe haber errores graves nuevos.
2. Lanza `make eval-apartados`: los casos que no has mirado tampoco deben empeorar. Si dice `no medible`, sus grabaciones también han caducado y tiene que renovarlas quien los guarda.

> [!NOTE]
> Al grabar de nuevo contesta otra vez todo el grafo, no solo tu pieza. La nota puede moverse un poco por azar. Si se mueve mucho, o en algo que no tocaste, averigua por qué antes de seguir; no grabes otra vez hasta que salga mejor.

### 9. Entrega y publica

1. Haz **un solo commit** con el cambio, el fichero de propuesta y las grabaciones nuevas, y pide que lo revisen. Incluye la tabla de antes y después, y lo que cuesta de más o de menos.
2. Cuando esté aceptado, que se instale la versión nueva del sistema.
3. **Publica el cambio en Configuración**, si es de los que se cambian ahí. Hasta entonces, las reviews de verdad siguen como antes. Dónde se cambia cada cosa está en el [capítulo 7](aplicar-el-cambio#paso-1-publicarlo-para-las-reviews-de-verdad).
4. La medición del paso 8 es el punto de partida de la siguiente vuelta.

Si al final descartas el cambio, vuelve a la rama principal y repite el comando del paso 6. Si no, el servicio seguirá midiendo tu rama.

## Cuándo grabar

Una grabación caduca cuando cambia **lo que se le pregunta** al modelo. Si solo cambia lo que se hace con las respuestas, sigue valiendo.

| Has cambiado… en el código | ¿Hay que grabar? | ¿Avisa «Medir»? |
|---|---|---|
| Cuánto se publica, o las reglas de la política | No | — |
| Verificar **menos** comentarios | No | — |
| Verificar **más** comentarios | Sí, los casos que pasaban del límite | Sí, «No se pudo medir» |
| La guía de un paso | Sí | Sí, «No se pudo medir» |
| Quitar o añadir un revisor | Sí: el orquestador recibe la lista de revisores | Sí, «No se pudo medir» |
| Cómo se reparte el código | Sí | Sí, «No se pudo medir» |
| **El modelo de un paso** | **Sí** | **No** |
| El código de un caso | Sí, ese caso | Sí, sale «caducada» |
| Solo las respuestas de un caso (qué es fallo y qué es trampa) | No | — |
| Algo publicado en Configuración | No | — |

> [!WARNING]
> El cambio de modelo es el más traicionero. La medición con grabación sale **idéntica**, porque sigue usando las respuestas del modelo anterior, y nada te avisa. Si cambias un modelo de fábrica, graba siempre.

Tampoco grabes:

- **Para probar una idea.** Para eso están las pruebas del paso 4.
- **Porque la nota es mala.** La grabación no la estropea: la enseña.
- **Por costumbre, cada cierto tiempo.** Si nada ha cambiado, solo cambias una tirada por otra y pierdes la comparación con lo anterior.

### Con qué código se graba

**Grabar de nuevo** usa el código que tiene instalado el servicio que mide, no el de tu carpeta. Si te saltas el paso 6, grabas las respuestas de la versión antigua: pagas y no te sirven.

> [!TECH]
> Desde una rama también se puede grabar por consola con `make eval RECORD=1`. Escribe directamente en el fichero del caso, sin provisional, y gasta sin pedir confirmación. Esa medición no se ve en el escritorio, porque la consola no llega a la base de datos. El revisor de Corrección tiene además una grabación suya, `recorded.json`, que caduca con sus propios cambios: se renueva con **Grabar de nuevo** y **Un solo revisor**.

## Cuándo hacer oficial una grabación provisional

Mientras no lo hagas, nadie más usa esa grabación. Se hace con el botón **Hacerla oficial** de su pantalla, que la guarda con un commit, o por consola ([cómo se hace](aplicar-el-cambio#hacerla-oficial)). En los comandos se llama **promover una candidata**.

**Hazla oficial cuando se cumpla todo esto:**

- [ ] La oficial ha caducado, has cambiado un modelo o el caso no tenía ninguna.
- [ ] La grabaste con el mismo código que va a quedar en el repositorio.
- [ ] La has medido con **Medir con esta grabación** y entiendes el resultado, aunque no sea mejor.
- [ ] El repositorio está en la rama del cambio que la hizo necesaria: el commit va ahí.

**No la hagas oficial si:**

- la oficial sigue valiendo y esta solo ha salido mejor. Eso es suerte, no una mejora;
- has grabado varias y esta es la más bonita;
- el cambio que probabas se ha descartado.

Las que descartes no molestan. Se guardan las 20 más recientes de cada caso.

> [!NOTE]
> Una **propuesta** (el fichero `.yaml` del examen) no se promueve, aunque el comando también la llame `CANDIDATA`. Si gana, pasas el cambio a mano al código o a Configuración, como en los pasos 6 y 9.

## Cuándo crear cada cosa

| Crea… | Cuando… | No lo hagas para… |
|---|---|---|
| Una **propuesta** (`.yaml`) | Quieres probar una guía o un modelo | Quitar revisores o publicar menos: el barrido ya lo prueba |
| Un **caso de prueba** | Un revisor tiene pocos datos, o una review de verdad falla de una forma que ningún caso recoge | Subir la nota |
| Un **caso apartado** | Llevas varias vueltas mirando los mismos casos, o hay pocos apartados | Que lo use quien afina: no puede verlo |
| Una **grabación completa** | Hay un caso nuevo, o has cambiado una guía, un modelo o la lista de revisores | Una prueba suelta |

Cómo se hacen los dos tipos de caso está en el [capítulo 8](crear-un-caso).

## Tres vueltas de ejemplo

**Quieres publicar menos comentarios.** Mides, lanzas `make eval-barrido` y miras las filas `publish_quota`. Decides que compensa. Cambias el valor en una rama, actualizas el servicio que mide y mides: todos los casos siguen teniendo nota. **No grabas nada.** Commit, revisión e instalación.

**Quieres que el verificador pare más trampas.** Mides, escribes una propuesta con su guía nueva y lanzas `make eval-examen NODO=verifier`. El primer intento sale `no concluyente`: lo descartas. El segundo sale `mejora`. Cambias la guía de fábrica en una rama, actualizas el servicio que mide y mides: «No se pudo medir», como era de esperar. **Ahora sí grabas**, los siete casos desde el escritorio y la completa, y haces oficiales las nuevas. Compruebas, commit con todo junto, revisión e instalación. Han sido dos exámenes de pago y una sola ronda de grabaciones.

**Quieres quitar el revisor Adversarial.** El barrido dice que no se pierde nada, pero su fiabilidad es «Sin datos». **Paras y creas casos** con fallos de los suyos, los grabas y repites el barrido. Si aun así no aporta, lo quitas en una rama. Hay que grabar, porque cambia la lista que recibe el orquestador. Después lo apagas también en Configuración.
