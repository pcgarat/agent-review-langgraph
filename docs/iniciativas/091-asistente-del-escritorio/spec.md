Última modificación: 2026-12-27 | Creado: 2026-12-27

# Un asistente que conoce el proyecto entero

> **Estado:** aprobada

## Objetivo

Que el escritorio tenga a quien preguntarle cualquier cosa del sistema, como a la
persona que mejor lo conoce: qué hace, cómo, por qué se decidió así, qué dice el
código y qué está pasando ahora.

| Clase | Ejemplo | De dónde sale |
|---|---|---|
| Cómo funciona | «¿Cómo funcionan las evaluaciones?», «¿Qué hace el verificador?» | Documentos vivos, serie didáctica y código |
| Por qué | «¿Por qué el verificador usa otro modelo?» | ADR y specs |
| Diales | «Quiero que gaste menos, ¿qué toco y qué pierdo?» | Catálogo de diales, lo publicado, y el código que lee cada dial |
| Evaluaciones | «¿Por qué empeoró esta medición?» | La medición, su comparación y cómo se calcula |
| Reviews | «¿Qué pasó con el PR 107?» | Estado, histórico, ficha y registro |
| Mejorar el grafo | «La review comenta demasiado, ¿qué hago?» | La última medición, el procedimiento de la 088 y qué prueba responde a cada duda |

Una respuesta buena cruza clases: explica el concepto y lo enseña con los datos de
quien pregunta.

La ayuda de la [084](../archivo/084-ayuda-del-escritorio/spec.md) no resuelve esto.
Describe las pantallas elemento a elemento, reparte cada idea entre glosario,
pantallas y guías, y no tiene una página que cuente cómo funciona una evaluación. De
lo que no es Evaluaciones no dice nada. El conocimiento existe, pero en `docs/` y en
el código, y ninguno llega al escritorio.

El asistente **lee y propone; no ejecuta**. Un cambio de diales va al borrador de
Configuración y una medida, a su formulario. Publicar y lanzar siguen siendo acciones
de la persona, con sus confirmaciones de hoy.

## No-objetivos

- Publicar diales, lanzar o cancelar reviews, medir, decidir en la bandeja o
  reiniciar servicios.
- Cambiar código, o escribir y medir por su cuenta la guía candidata de un nodo: eso
  es del analista de la [088](../archivo/088-evaluador-que-afina-el-grafo/spec.md). El asistente
  sí acompaña: dice qué fallo atacar, propone la hipótesis, elige la prueba, da la orden
  exacta y explica el resultado.
- Leer el código del repo revisado, más allá de lo que ya enseña la ficha.
- Dar acceso a los casos apartados (088 D11), ni a sus cifras.
- Responder por Teams o por consola.

## Decisiones

Aprobadas con la spec el 2026-12-27.

### Qué sabe

- **D1. El corpus es el proyecto entero.** Documentos vivos, `CONTEXT.md`, ADR, serie
  didáctica, specs (también las archivadas), el código de `src/` y `escritorio/src/`,
  el harness de `tests/eval/`, `docker-compose.yml` y el `Makefile`. A 2026-12-27 son
  unos 2,9 millones de caracteres de documentación y 3,2 de código. Quedan fuera
  `secrets/`, `data/`, `var/` y cualquier `.env`.
- **D2. Es el conocimiento de la versión desplegada.** El corpus se indexa al
  construir la imagen, con la huella del código. Así no explica una versión que no es
  la que corre.
- **D3. Base fija más búsqueda.** No cabe entero en una llamada. Siempre lleva
  `CONTEXT.md` y un mapa del sistema (qué piezas hay y dónde se explica cada una). El
  resto lo busca y lo lee: puede encadenar búsquedas, abrir un apartado, seguir un
  enlace y leer la función que lo confirma.
- **D4. Búsqueda por texto, con SQLite FTS5.** Va en la biblioteca estándar, no pide
  otro servicio y encuentra bien identificadores y nombres propios. El modelo prueba
  sinónimos (`trampa`, «señuelo»). Si el banco de preguntas enseña fallos por
  vocabulario, se añade búsqueda semántica con ese dato.
- **D5. Cada fuente tiene su autoridad.** Cómo es hoy: el código y, después, los
  documentos vivos. Por qué: los ADR vigentes. Qué se pensó entonces: las specs
  archivadas, que se citan como historia. Si dos fuentes se contradicen, lo dice y
  manda el código.
- **D6. La ayuda de la 084 solo sirve para decir dónde se pulsa,** hasta que se
  reescriba (corte 2).
- **D7. También sabe del oficio.** Puede explicar qué es la precisión, un *replay* o
  un grafo de estado con conocimiento general, y lo distingue de lo que afirma de este
  sistema, que siempre sale de una fuente.

### Cómo responde

- **D8. Explica a quien no sabe nada.** Por defecto supone que quien pregunta no conoce
  el proyecto, ni los modelos, ni cómo se evalúan. Empieza por el problema que se
  resuelve, usa un ejemplo concreto con datos de este despliegue, explica cada palabra
  propia la primera vez y termina en qué hacer con ello. Si la persona demuestra que ya
  sabe, baja al detalle. Una pregunta «cómo funciona» no se responde sin el «para qué me
  sirve».
- **D9. Cada afirmación sobre el sistema lleva su fuente,** en un enlace que abre la
  medición, la review, el dial o el fragmento del documento o del código.
- **D10. Las cifras las calcula el código.** Las herramientas devuelven totales y
  diferencias ya hechos, con las funciones que usa la pantalla.
- **D11. Si no lo encuentra, lo dice** y cuenta dónde ha mirado.
- **D12. Sabe qué tienes delante.** El escritorio manda la pestaña activa y su
  identificador. Se ve encima de la caja de texto y se puede quitar.

### Cómo se monta

- **D13. Servicio aparte.** Un proceso `asistente` corre el bucle y llama al modelo.
  `web` sigue sin la clave del modelo y sin llamarlo, como en
  [ADR-0078](../../adr/0078-el-gold-set-se-opera-desde-el-escritorio.md). Lleva un ADR
  nuevo.
- **D14. Permiso de lector, siempre.** Lee los datos por la API de `web` con una sesión
  corta de rol `lector`, también cuando pregunta un operador. No recibe `DATABASE_URL`,
  `REDIS_URL` ni otro secreto que `LLM_API_KEY` y su propio bearer. Hoy el rol sale de
  la cuenta: una sesión tiene que poder llevar un rol menor que el de su usuario.
- **D15. Bucle propio sobre `LlmPort`,** con tope de turnos y de tamaño de lectura. No
  es un grafo nuevo: no hay pausas que persistir.
- **D16. Modelo y topes de gasto en diales propios,** fuera de `ROLES`: no son de la
  review y no entran en la foto de un hilo.
- **D17. La conversación es de su usuario.** Se guarda en Redis con caducidad y se puede
  borrar.
- **D18 (2026-12-27, P1).** Lo puede usar el rol `lector`, con tope por usuario.
- **D19 (2026-12-27, P2).** El código y la documentación de este repo pueden ir al
  proveedor de modelos actual. El modelo se elige por dial; el banco dice cuál explica
  mejor.

## Diseño

```mermaid
flowchart LR
    DESK["escritorio<br/>panel Asistente"] -->|"pregunta + pestaña activa"| WEB["web<br/>sesión · conversación"]
    WEB -->|"bearer + sesión de lector"| ASIS["asistente<br/>bucle"]
    ASIS -->|"busca y lee"| IDX[("índice del proyecto<br/>documentos y código")]
    ASIS -->|"datos (rol lector)"| WEB
    ASIS --> LLM["proveedor LLM"]
    ASIS -->|"pasos, respuesta, tarjetas"| WEB
    WEB -->|SSE| DESK
```

### Herramientas

| Herramienta | Qué hace | Estado |
|---|---|---|
| `buscar` | Busca en el corpus, con filtro por clase de fuente. Devuelve fragmentos con su ruta, su autoridad y su fecha | Nueva |
| `leer` | Un apartado de un documento, o una función o un rango de un fichero | Nueva |
| `dial`, `diales_buscar` | Explicación, valor publicado y de fábrica, si exige reinicio y dónde se usa | Nueva: `GET /api/config` da valores, no la explicación |
| `mediciones`, `medicion`, `comparar_mediciones`, `casos` | Datos del gold set, resumidos | Sobre la API actual |
| `reviews_estado`, `reviews_historico`, `review` | Cola, pausas, histórico y ficha por apartados | Sobre la API actual |
| `proponer_diales`, `proponer_medida` | Tarjeta validada, sin guardar ni encolar | Nuevas |

### El listón: «¿Cómo funcionan las evaluaciones?»

Esta es la respuesta de referencia. Las cifras son de `make eval` y `make eval-barrido`
del 2026-12-27; el asistente pondría las del momento.

> **El problema.** Cuando alguien propone un cambio de código, nuestro sistema lo lee y
> deja comentarios: «aquí hay un fallo». No lo hace un solo programa, sino una cadena de
> pasos. Unos revisores leen el cambio, cada uno buscando una clase de fallo. Un
> verificador intenta desmentir lo que dicen. Un filtro decide qué se publica. A esa
> cadena la llamamos *grafo*.
>
> Casi todos los pasos preguntan a un modelo de inteligencia artificial, y su conducta
> depende de instrucciones y ajustes que puedes cambiar. ¿Cómo sabes si un cambio lo
> mejora? Mirar un par de reviews no basta: puede salir bien por suerte, o arreglar una
> cosa y estropear otra.
>
> **La idea.** Le ponemos un examen con las respuestas ya escritas. Son siete cambios de
> código inventados. En cada uno, una persona anotó dos cosas:
>
> - **Los fallos de verdad.** En uno, el IVA se calcula multiplicando por 21 sin dividir
>   entre 100: por 100 € cobra 2.100 €. El sistema tiene que verlo.
> - **Las trampas.** En el mismo caso, una etiqueta enseña el precio en céntimos. Parece
>   un error, pero está hecho a propósito. El sistema tiene que callarse.
>
> **La nota.** Son dos preguntas, y hacen falta las dos: de los fallos que había, ¿cuántos
> encontró? Y de lo que comentó, ¿cuánto valía? Quien comenta todas las líneas encuentra
> todos los fallos, pero nadie lo leería.
>
> **Cómo estamos hoy.** De 23 fallos encuentra 20. Pero, antes del filtro final, para
> encontrarlos propone 106 comentarios, y 83 sobran. Ahí está lo que hay que mejorar:
> no busca mal, habla demasiado.
>
> **Cómo se usa para mejorar el grafo.**
>
> 1. **Mide antes de tocar nada.** Es tu punto de partida. Es gratis, porque las
>    respuestas del modelo están grabadas y se repiten sin volver a preguntarle.
> 2. **Elige un solo fallo y busca en qué paso se perdió.** La medición lo dice, y eso
>    señala la pieza que hay que tocar:
>
>    | Lo que ves | La pieza | La prueba |
>    |---|---|---|
>    | Ningún revisor lo vio | Las instrucciones o el modelo del revisor | Pagando |
>    | No se llamó al revisor adecuado | El paso que elige revisores | Pagando |
>    | Lo vio, pero el verificador lo desmintió | El verificador | Pagando; gratis si solo cambias qué verifica |
>    | Lo vio, pero no cupo en lo publicado | El número máximo de comentarios | Gratis |
>    | Sobran comentarios | Quién los propone y qué se verifica | Gratis para empezar |
>
> 3. **Escribe qué crees que pasa.** «El revisor X aporta ruido y ningún acierto.» Cambia
>    una sola cosa; si cambias dos, no sabrás cuál funcionó.
> 4. **Pruébalo por lo barato.** Quitar un revisor o mover un límite solo reordena
>    respuestas ya grabadas: `make eval-barrido` prueba esas variantes de una vez, gratis.
>    Cambiar instrucciones o modelo obliga a preguntar de nuevo: `make eval-examen` lo
>    hace solo con ese paso, y cuesta dinero.
> 5. **Desconfía del resultado.** El modelo no contesta siempre igual. Por eso el examen
>    se repite tres veces con lo de antes y tres con lo nuevo. Si la diferencia es menor
>    que esa variación, sale «no concluyente»: no has mejorado nada que puedas demostrar.
> 6. **Compruébalo con casos nuevos.** Si solo miras estos siete, acabarás preparando al
>    sistema para aprobar este examen, no para revisar mejor. Para eso están los casos
>    apartados, que no ve quien ajusta. Todavía están por escribir.
> 7. **Aplícalo y vuelve a medir.** Una persona publica el cambio. Esa medición es el
>    nuevo punto de partida.
>
> **Un ejemplo de verdad.** Hay un revisor, *adversarial*, que imagina cómo romper el
> código. ¿Y si lo quitamos? Es gratis probarlo. En los tres casos grandes o medianos con
> grabación completa:
>
> | | Con él | Sin él |
> |---|---|---|
> | Fallos encontrados | 11 de 14 | 11 de 14 |
> | Trampas en las que cae | 6 | 3 |
> | Consumo del modelo (tokens) | 2,07 millones | 1,73 millones |
>
> Encuentra lo mismo, se equivoca menos y gasta un 16 % menos. Parece evidente quitarlo.
> **Pero no lo es:** ninguna de las 53 anotaciones del examen es de la clase de fallo que
> busca ese revisor. Es como despedir al electricista porque no arregló ningún grifo. El
> examen dice cuánto molesta, no cuánto vale. Lo correcto es escribir antes un par de
> casos con fallos de los suyos y repetir la prueba.
>
> **Tu siguiente paso.** Abre la última medición y dime qué te molesta más: lo que se le
> escapa o lo que sobra. Con eso elegimos el primer cambio.

Lo que la hace buena, y lo que puntúa el banco: no da nada por sabido, usa un ejemplo de
código que se entiende sin programar, da las cifras reales, dice qué cuesta y qué no,
enseña a desconfiar de una mejora aparente y termina en una acción.

### Panel

Pestaña de Dockview, con un botón junto al de ayuda. Vacía, enseña preguntas de ejemplo
según la pantalla. Mientras trabaja, enseña los pasos («Leyendo ADR-0071»). `LlmPort`
solo emite en directo el razonamiento, así que en el primer corte la respuesta llega
entera. Se pinta sin HTML crudo y sin cargar imágenes externas.

### Vocabulario de Evaluaciones

*(Enmienda, 2026-12-27.)* La ayuda de Evaluaciones (AS24 y AS26) se adelantó al corte 1,
a petición de una persona, así que no recoge preguntas del asistente. Con ella cambian
los nombres que se ven en el escritorio, que la
[086](../archivo/086-evaluaciones-en-claro/spec.md) había fijado y que se leían como
traducciones: *casos de prueba* (no «de referencia»), *trampa* («señuelo»), *con
grabación* («repetición»), *con el modelo real* («en vivo»), *grabar de nuevo*
(«regrabar»), *errores graves* («controles fallidos»), *grabación provisional*
(«candidata») y *un solo revisor* («de fábrica»). Los códigos de la base, la API y la
consola no cambian. La lista completa está en `CONTEXT.md`.

### Cortes

1. **Preguntar.** Índice, servicio, panel y lecturas de datos.
2. **Ayuda nueva.** Se reescribe la de Evaluaciones y se añade «Cómo funciona» (la
   review de principio a fin, los revisores, el verificador, la política y la pausa),
   con las preguntas y respuestas que hayan funcionado en el corte 1. La aprueba una
   persona leyéndola.
3. **Proponer diales.**
4. **Proponer medidas.**
5. **Barrido y examen desde el escritorio.** Hoy solo se lanzan por consola, así que
   hasta aquí el asistente da la orden y explica la salida que se le pegue. Este corte
   necesita su propio diseño.

## Riesgos

- **Que explique mal con mucha seguridad.** Mitigación: D5, D9, D11 y el banco de
  preguntas, que puntúa una persona.
- **Historia contada como presente.** Las specs son la parte mayor de la documentación
  y muchas describen algo que ya cambió. Mitigación: D5, y preguntas trampa sobre
  decisiones sustituidas en el banco.
- **Instrucciones escondidas en un PR.** Hallazgos, títulos y registros llevan texto
  ajeno. Mitigación: se entregan como datos delimitados, ninguna herramienta escribe y
  la sesión es de lector (D14).
- **Gasto y lentitud.** Más conocimiento son más lecturas por pregunta. Mitigación:
  topes por pregunta y por usuario y día (D16), y medir tokens y tiempo en el banco.
- **Datos que salen al proveedor.** Al modelo le llegan fichas, hallazgos y fragmentos
  de este repo (D19).

## Criterios de hecho

- Un banco versionado de unas 60 preguntas cubre las seis clases, preguntas que cruzan
  varias, decisiones ya sustituidas y cosas sin respuesta. Cada una fija qué debe
  afirmar, qué fuente debe citar y qué no puede decir. Al menos diez son de mejorar el
  grafo, y alguna lleva una mejora engañosa como la del ejemplo.
- Una persona que no conoce el proyecto puntúa si lo entiende y si sabría qué hacer
  después, además de si es correcto. El corte 1 no se cierra
  sin su visto bueno.
- Un test recorre las rutas de comando de `web` con la sesión del asistente y todas
  responden `403`.
- Un test comprueba que el índice no contiene nada de `secrets/`, `data/`, `var/` ni un
  `.env`, y otro, que el servicio solo recibe los secretos de D14.
- Una tarjeta no cambia nada publicado hasta que la persona pulsa «Publicar».
- Los documentos vivos y `CONTEXT.md` describen el servicio; `make ci` en verde.

## Preguntas abiertas

Ninguna. La P1 se resolvió en D18 y la P2 en D19 (2026-12-27).
