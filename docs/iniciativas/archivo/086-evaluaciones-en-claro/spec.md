Última modificación: 2026-12-24 | Creado: 2026-12-24

# Evaluaciones en claro: cada medición con nombre y en español

> **Estado:** implementada (2026-12-24, PR #131)
>
> **Implementada:** 2026-12-24. El campo `cases` en `Run.summary()` (`src/agent_review/eval_runs.py`); los nombres en `escritorio/src/help/evalTerms.ts` y `escritorio/src/panels/desk/runLabel.ts`; la ayuda en `src/agent_review/help/evaluaciones/`.

## Objetivo

Que quien usa Evaluaciones entienda lo que ve sin traducir de cabeza. Hoy hay dos
problemas, y esta iniciativa arregla los dos:

1. **La lista no distingue unas mediciones de otras.** Cada línea dice
   `conclusión · modo` y nada más. En la lista real hay tres `muestra · muestra` y
   tres `base · replay` idénticas, sin fecha, sin hora y sin decir qué casos se
   midieron. Para encontrar la de hace un rato hay que abrirlas una a una.
2. **Los nombres son calcos del inglés o del código.** «Compuerta» (*gate*),
   «banco» (*bench*), «promover» (*promote*), «corrida» (*run*, que en España
   suena a toros), «replay», «recall», «roster», o códigos sin tilde como
   `invalida` y `fabrica`. La ayuda de la
   [084](../084-ayuda-del-escritorio/spec.md) los explica, pero un nombre
   que necesita explicación es un nombre que se puede mejorar.

Lo que hoy distingue de verdad a unas mediciones de otras, visto en la base
(2026-12-24): el modo, el alcance (7 casos o uno), la conclusión, la
configuración (`fabrica` o `publicada`) y la fecha. `origin` es siempre
`escritorio` y ninguna trae `commit`.

## No-objetivos

- **Cambiar los códigos guardados.** La base, la API, `labels.yaml`, los ADR y la
  consola (`make eval`) siguen diciendo `compuertas`, `trampa`, `replay`,
  `fabrica`… Cambia lo que se ve, no el dato. Las mediciones viejas se leen con los
  nombres nuevos sin migrar nada.
- Poner el recall o el gasto en la lista. La ficha ya lo enseña.
- Filtrar, buscar o agrupar mediciones. Con cien como tope (`RUN_CAP`), la lista
  ordenada por fecha basta.
- Que el usuario ponga nombre a una medición: el nombre se deduce de lo guardado.
- Los términos que no son de Evaluaciones (persona, hallazgo, ficha, review) se
  quedan como están en este corte (P4).

## Decisiones

Aprobadas el 2026-12-24, con P1–P7 en la opción propuesta.

### Los nombres nuevos

- **D1. Se cambia lo que ve la persona**: el escritorio, la ayuda (glosario,
  pantallas y guías) y `CONTEXT.md`. Una sola tabla del escritorio
  (`escritorio/src/help/evalTerms.ts`) traduce cada código a su nombre y a su
  término del glosario. Hoy solo da el término.
- **D2. El vocabulario.** Cada fila dice qué se ve hoy, qué se verá y por qué. Lo
  que no está en la tabla se queda como está.

  **Casos y anotaciones**

  | Hoy | Propuesta | Por qué |
  |---|---|---|
  | Gold set | **Casos de referencia** | «Gold set» es inglés. Son casos anotados a mano que sirven de referencia |
  | Etiqueta (del caso) | **Anotación** | «Etiqueta» ya nombra las pastillas de color de la pantalla. La anotación es la marca que pone una persona |
  | Esperada | **Defecto esperado** | Dice qué es |
  | Trampa | **Señuelo** | Parece un defecto y está para ver si la review pica. «Trampa» suena a hacer trampas |
  | Aceptable | **Tolerado** | Ni suma ni resta: se tolera que salga |
  | Dificultad `local` · `cruce` · `ajeno` | **mismo fichero** · **otro fichero del cambio** · **fuera del cambio** | «Cruce» y «ajeno» no se entienden sin la definición. `obvio` y `sutil` se quedan |

  **Mediciones y resultados**

  | Hoy | Propuesta | Por qué |
  |---|---|---|
  | Corrida | **Medición** | En España «corrida» evoca los toros. La ayuda ya la define como «una medición guardada» |
  | Conclusión | **Resultado** | Es la palabra de uso común |
  | `base` | **Aprobada** | Todo se midió y ningún control falló |
  | `compuertas` | **Controles fallidos** | Ver «Control obligatorio» |
  | `invalida` | **No medible** | No es un cero: no hay número. Hoy sale además sin tilde |
  | `no concluyente` | **Sin diferencia clara** | Dice lo que pasó: unas métricas suben y otras bajan |
  | `muestra` | **Diagnóstico** | Sirve para mirar caso a caso, no para comparar |
  | `abierta` | **En curso** | Todavía no ha terminado |
  | Origen `cli` | **consola** | Como la llama el resto de la ayuda |

  `mejora` y `empeora` se quedan.

  **Modos y configuraciones**

  | Hoy | Propuesta | Por qué |
  |---|---|---|
  | Replay (botón y etiqueta `replay`) | **Repetición** | Repite las respuestas grabadas sin llamar al modelo |
  | `live` (etiqueta) | **En vivo** | El botón ya lo dice; la etiqueta enseña el código |
  | `muestra` (etiqueta de modo) | **Reviews completas** | Lo que se hizo |
  | Banco | **Comparativa** | Compara dos configuraciones. «Banco» es un calco de *bench* |
  | Lanzar como reviews | **Lanzar reviews completas** | Dice qué se lanza |
  | Usar en replay | **Usar en una repetición** | Sigue a «Repetición» |
  | `fabrica` | **De fábrica** | Con tilde y como se dice |
  | `auto` | **Por grupos** | Parte el cambio en grupos de ficheros relacionados |
  | `publicada` | **Del despliegue** | La que tiene publicada el despliegue |
  | mismo camino | **Sin partir** | El cambio no se partió: siguió como el de fábrica |
  | Herramientas | **Leer otros ficheros** | Lo que permite |

  `Regrabar`, `Verificador` y `Configuración` se quedan.

  **Métricas y comparación**

  | Hoy | Propuesta | Por qué |
  |---|---|---|
  | Recall (`0.6667`) | **Encontrados** (`2 de 3 · 67 %`) | Dice qué mide, con números que se leen sin calcular |
  | Cobertura | **Ficheros revisados** | Para no confundirla con la cobertura de tests |
  | Veredicto `base` | **referencia** | Es la fila contra la que se compara |
  | Dominancia | **Regla de mejora** | «Dominancia» es jerga de optimización |

  `Precisión`, `Veredicto` y `Comparar con…` se quedan.

  **Controles**

  | Hoy | Propuesta | Por qué |
  |---|---|---|
  | Compuerta (columna «Compuertas») | **Control obligatorio** (columna «Controles») | «Compuerta» es un calco de *gate*. Es un control que no admite fallos |
  | `p0` | **P0 no encontrado** | Dice qué falló |
  | `trampa` (control) | **Señuelo publicado** | Con la 085, «P0/P1 falso publicado» cuando no hubo señuelo |
  | `lote` (control) | **Parte sin revisar** | Un trozo del cambio quedó fuera |
  | `invalida` (control) | **No medible** | Como el resultado |
  | Guardia | **Prueba de regresión** | Es eso: repetir la medida de fábrica y exigir que no falle ningún control |
  | Casilla «Estricta» | **Fallar si falla un control** | Dice qué hace |
  | «La guardia estricta fallaría» | **«La prueba de regresión fallaría»** | Sigue a «Prueba de regresión» |
  | Medida inválida | **Caso no medible** | Sigue a «No medible» |

  **Por qué se perdió un defecto**

  | Hoy | Propuesta | Por qué |
  |---|---|---|
  | Causa (columna «Causas») | **Motivo** (columna «Por qué se perdió») | Es la pregunta que responde |
  | `acierto` | **Encontrado** | Sigue a «Encontrados» |
  | `trampa` (motivo) | **Señuelo publicado** | Como el control |
  | `invisible` | **Fuera de su vista** | Sin leer otros ficheros no podía verlo |
  | `lote` (motivo) | **Fichero sin revisar** | Distinto del control: aquí es el fichero del defecto |
  | `puerta` | **No entró en la review** | La puerta de entrada dejó fuera a quien le tocaba |
  | `roster` | **No lo eligió el orquestador** | Quien le tocaba no estaba en el reparto |
  | `ancla` | **Mal situado** | Habló del defecto en otro fichero o en otra línea |
  | `revisor` | **No lo vio** | Lo tuvo delante y no lo encontró |

  **Grabaciones, acciones y piezas**

  | Hoy | Propuesta | Por qué |
  |---|---|---|
  | Versionada | **Oficial** | La que está en el repositorio y usa la prueba de regresión |
  | «no casa» (grabación) | **desactualizada** | La huella ya no coincide: el caso o la pregunta cambiaron |
  | Promover | **Hacer oficial** | Sigue a «Oficial». «Promover» es un calco de *promote* |
  | Trabajo de evaluación (`corriendo`, `hecho`) | **Medición en marcha** (`en marcha`, `terminada`) | Lo que es para quien espera |
  | Código de la corrida | **Versión del código** | Es una firma de qué programa se midió |
  | Harness | **Medidor** | Inglés |
  | Matcher | **Cotejo de hallazgos** | Inglés. Coteja cada hallazgo con las anotaciones |

  `Caso`, `Tamaño`, `Hallazgo`, `Grabación`, `Candidata`, `Huella`, `Llamadas`,
  `Medir`, `Estimación de gasto`, `Commit`, `Ficha` y `Operador` se quedan.

- **D3. `CONTEXT.md` adopta los nombres nuevos** en su sección de evaluación. Cada
  entrada dice el código entre paréntesis («**Control obligatorio** (en el código,
  `gate` y la conclusión `compuertas`)»), para que quien lea el código lo
  encuentre. Los ADR no se reescriben: son historia.
- **D4. Las anclas y los nombres de las páginas de la ayuda siguen a los nombres
  nuevos** (`glosario#control-obligatorio`, `pantalla-mediciones`,
  `guia-pasar-la-prueba-de-regresion`…). `tests/test_help_content.py` ya comprueba
  que no quede ningún enlace ni `HelpTip` roto.

### El nombre de cada medición

- **D5.** **El nombre se arma en el escritorio** con una sola función
  (`runLabel`) a partir del resumen de la medición. La API no inventa texto: solo
  añade el dato que falta, los casos.
- **D6.** **El resumen de `GET /api/eval-runs` gana `cases`**: los nombres de los
  casos de la medición, distintos y ordenados. Sale de `eval_run_cases`, que ya
  existe, así que vale también para las mediciones viejas. Es un campo nuevo: quien
  lee la API hoy no se rompe.
- **D7.** **Qué se hizo**, según `command` y `mode`:

  | `command` | `mode` | Texto |
  |---|---|---|
  | `eval` | `replay` | Repetición |
  | `eval` | `live` | En vivo |
  | `banco` | `replay` | Comparativa |
  | `launch` | `muestra` | Reviews completas |
  | otro | otro | el `command` tal cual |

- **D8.** **El alcance**: con un caso, su nombre; con dos o tres, los nombres
  separados por comas; con más, «N casos». El tooltip de la línea los enumera
  todos (P1).
- **D9.** **La fecha** es `created_at` en la hora local del escritorio, con
  `Intl.DateTimeFormat('es-ES', { dateStyle: 'medium', timeStyle: 'short' })`. Hoy
  «Comparar con…» corta la cadena ISO y enseña la hora UTC: pasa a usar la misma
  función.
- **D10.** **El resultado** sale como etiqueta de color, con el nombre de D2 y su
  tooltip del glosario: «Aprobada» en verde, «Controles fallidos» en naranja, «No
  medible» en rojo, «Diagnóstico» en azul y «En curso» en gris.
- **D11.** **El mismo nombre en los tres sitios que nombran una medición**: la
  lista, el selector «Comparar con…» de la ficha y el título de la pestaña, que hoy
  es el id (`ev-a68c321d`). El id pasa al tooltip de la línea y a la ficha (P2).

## Diseño o contrato

Cada línea de la lista, en dos renglones:

```
Repetición · 7 casos                    [No medible]
24 dic 2026, 02:40 · De fábrica
```

- **API.** `Run.summary()` (`src/agent_review/eval_runs.py`) añade
  `"cases": [...]`. En memoria sale de `run.cells`. En Postgres, `list_runs()`
  pide los casos de las mediciones listadas en una segunda consulta agregada
  (`array_agg(DISTINCT case_name ORDER BY case_name)` agrupada por `run_id`), no
  una por medición. `GET /api/eval-runs/{id}` añade el mismo campo.
- **Escritorio.**
  - `evalTerms.ts` pasa de «código → término» a «código → nombre y término», para
    resultados, modos, configuraciones, controles, motivos, dificultades y estados
    del trabajo. Las pantallas pintan el nombre, no el código.
  - `runLabel(run)` y `runWhen(run)` en `escritorio/src/panels/desk/runLabel.ts`,
    con tests. Los usan `EvalNav.tsx`, `EvalCard.tsx` («Comparar con…» y su
    cabecera) y `evalTabs.ts` (título de la pestaña).
  - Los textos fijos de `EvalNav.tsx`, `EvalCard.tsx`, `GoldsetCard.tsx`,
    `CandidateCard.tsx` y `JobProgress` (botones, columnas, avisos) siguen a D2.
  - El menú se sigue llamando «Evaluaciones». La pestaña «Gold set» pasa a «Casos
    de referencia».
- **Ayuda.** El glosario, las cuatro pantallas, las diez guías y la portada de
  Evaluaciones se reescriben con los nombres de D2 y las anclas de D4. Cada
  entrada del glosario cuyo código difiere del nombre lo dice en su «Para
  profundizar» («En el código, `compuertas`»), para quien venga de la consola.
- **Documentos vivos.** `CONTEXT.md` (D3); `docs/operacion.md` §5 (el campo
  `cases`); `docs/desarrollo.md` §3, si la receta para añadir ayuda nombra los
  términos.

## Riesgos

- **Dos vocabularios a la vez.** La consola, los ADR y el código dicen
  `compuerta`; el escritorio, «control obligatorio». Lo mitigan D3 y la nota del
  glosario: el código siempre está a un clic.
- **Nombres largos** en columnas estrechas («No lo eligió el orquestador»). La
  etiqueta se corta con puntos suspensivos y el tooltip la dice entera.
- **Hora local frente a UTC:** la lista y la ficha tienen que enseñar la misma
  hora. Por eso una sola función (D9).
- **Pestañas abiertas con el título viejo:** dockview guarda el título en el
  layout. Las nuevas salen bien; una vieja conserva el id hasta que se cierra.
- **Choque con la 085**, que toca las mismas pantallas y textos (P6).

## Criterios de hecho

- Las ocho mediciones de hoy se distinguen en la lista sin abrirlas: cada línea
  tiene tipo, alcance, fecha y hora, resultado y configuración.
- Ninguna pantalla de Evaluaciones enseña un código de D2 en lugar de su nombre.
  Un test recorre las pantallas con datos de ejemplo y lo comprueba.
- «Comparar con…» y el título de la pestaña usan el mismo nombre y la misma hora
  local que la lista.
- `GET /api/eval-runs` trae `cases`, también para mediciones guardadas antes del
  cambio.
- La ayuda y `CONTEXT.md` usan los nombres nuevos.
  `tests/test_help_content.py` y `make docs-check` están en verde, y `make ci`
  también.

## Preguntas abiertas

Ninguna. Resueltas el 2026-12-24, todas en la opción propuesta:

- **P1.** El alcance se escribe «N casos», con la lista en el tooltip (D8).
- **P2.** El título de la pestaña también cambia, en corto: «Repetición · 7 casos
  · 02:40», sin la fecha si es de hoy (D11).
- **P3.** Regrabar y En vivo no se distinguen en este corte: `command` no cambia.
- **P4.** «Persona» se queda. Se decide cuando se escriba la ayuda de
  Configuración.
- **P5.** La salida de `make eval` no cambia.
- **P6.** La 086 va antes que la 085, y la 085 escribe sus textos con el
  vocabulario nuevo (enmienda anotada en su spec).
- **P7.** Los nombres de D2 se quedan como están.
