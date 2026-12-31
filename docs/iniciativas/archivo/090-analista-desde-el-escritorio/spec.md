Última modificación: 2026-12-31 | Creado: 2026-12-27

# El analista trabaja solo desde el escritorio

> **Estado:** implementada (2026-12-31)
>
> **Implementada:** 2026-12-31, en el PR #159. El analista, la pasarela y el `juez` viven en
> `src/agent_review/analyst/`; las decisiones, en el
> [ADR-0084](../../../adr/0084-el-analista-en-su-contenedor.md).
>
> **Se cerró sin una medida completa del `juez`**, por decisión de Paco. En la primera
> sesión real cayó por un 429 y en la segunda no llegó a correr. Aplicar un cambio solo está
> probado con un veredicto simulado. Queda como deuda en [`arquitectura.md`](../../../arquitectura.md) §7.

## Objetivo

Que el sistema se afine solo. Desde el escritorio, con un botón o de forma programada,
Claude Code lee una medición, busca qué falla, cambia lo que haga falta (guías, modelos,
diales o código), lo mide, repite hasta que mejora o se acaba el presupuesto, y entrega
el cambio juzgado y listo: un PR abierto o unos diales publicados.

El analista existe desde la [088](../088-evaluador-que-afina-el-grafo/spec.md), pero hay
que lanzarlo a mano desde una terminal. Esta iniciativa cambia tres cosas de la 088:

- El no-objetivo «un analista dentro del producto (pantallas, migración…)».
- La D14 (sin tope de gasto): sin nadie delante, hace falta un tope.
- La D15 (barrido y examen solo en la consola): el escritorio enseña los del analista.

La skill desde la terminal sigue funcionando igual.

## Principio

**Claude tiene todas las capacidades; lo que no tiene es la última palabra sobre su
propio trabajo.** Dentro de su contenedor hace lo que quiera, sin pedir permiso. Fuera de
él solo salen dos cosas, una rama y una propuesta de diales, y las mide otro proceso con
casos que Claude no ha visto.

El encierro de `claude-runner` (sin escritura) no se copia aquí: aquel lee código ajeno
de un PR; este trabaja sobre nuestro propio repo.

## No-objetivos

- Que Claude haga merge a `main` o cambie el examen con el que se le juzga.
- Conversar. Eso es el asistente de la [091](../../091-asistente-del-escritorio/spec.md),
  que explica y no ejecuta.
- Medir con el motor `claude`. La medida usa siempre el motor `llm`.
- Partir de una review real. Es un corte posterior: puede llevar código de un cliente, y
  este repo es público.

## Decisiones

Aprobadas con la spec el 2026-12-27.

### Qué puede hacer Claude

- **D1. `Bash`, escritura y red, sin preguntar.** Servicio nuevo `analista`, con el CLI de
  Claude y el entorno de desarrollo completo (`uv`, Node, `make`). Trabaja en un clon
  propio, en su volumen. Puede editar cualquier fichero, correr `make ci`, el barrido y el
  examen, y hacer commits. El contenedor es el límite: no monta el repo del host ni el
  socket de Docker.
- **D2. El modelo del grafo, por una pasarela.** Los exámenes en vivo funcionan desde el
  primer momento. Claude recibe una clave de sesión que solo vale dentro de la red del
  stack; la pasarela pone la del proveedor, cuenta el gasto y corta al llegar al tope. La
  clave real no puede acabar en un commit público y el tope no depende de que Claude
  obedezca.
- **D3. Rama y PR automáticos.** Claude hace los commits. Al cerrar, el proceso `analista`
  comprueba la rama, la sube y abre el PR, sin intervención. Usa un token propio de
  GitHub, limitado a este repo (`contents` y `pull_requests` en escritura), que Claude no
  recibe. La comprobación busca secretos y rutas protegidas (D5).
- **D4. Lee las mediciones.** Recibe exportadas en su clon la corrida de partida, las
  anteriores y el resultado de las sesiones pasadas, para no repetir hipótesis fallidas.
  No se conecta a la base de producción. Si un test necesita Postgres o Redis, usa unos
  vacíos, solo suyos.

### Quién juzga

- **D5. Un `juez` aparte.** Cuando Claude termina, el `juez` mide la rama en los casos
  vistos y en los apartados. El matcher, el veredicto y el gold set son los de `main`, no
  los de la rama. Una rama que toque el gold set, el harness, el matcher, la skill o los
  workflows de CI no se juzga: queda para que la revise una persona.
- **D6. La medida de los apartados pasa a ser en vivo para una candidata.** Hoy corre en
  *replay*, y una guía cambiada invalida la grabación. El `juez` corre fábrica y candidata
  en vivo, con *k* pasadas y el umbral de ruido de la 088 (D5), y ese gasto cuenta en el
  tope.
  **Enmienda del 2026-12-28.** Medir los siete casos vistos cuesta unas 2520 llamadas, más
  que el tope de una sesión. El `juez` lleva el suyo, `analyst_judge_max_calls` (5000), y
  el del día sube de 3000 a 7000. Para no pagar de más, los apartados solo se miden si los
  vistos mejoran, y las pasadas de fábrica se reutilizan siete días mientras el grafo de
  `main` no cambie.
  **Enmienda del 2026-12-31, aprobada ese día.** El `juez` mide sobre la **configuración
  publicada**, no sobre la fábrica: la pregunta es si la propuesta mejora lo que hay
  funcionando. Medir sobre la fábrica venía de la 088, que mide en el repo y con
  grabaciones; el `juez` mide en vivo y no lo necesita. Lee lo publicado una vez, al
  empezar, y corre con ello los dos lados; la propuesta va encima. El veredicto guarda la
  revisión que midió. Las pasadas de referencia se repiten si cambia un ajuste que lee el
  grafo. El examen que usa Claude durante la sesión sigue con las grabaciones de fábrica:
  es un filtro, y quien decide es el `juez`.
- **D7. Claude no ve el resultado de los apartados.** Va al PR solo como agregado y
  veredicto; en la memoria de sesiones (D4) entra únicamente si se aceptó o no.
  **Enmienda del 2026-12-30.** Al PR va solo el veredicto global, con la tabla de los
  vistos. El repo es público y Claude tiene Internet: una sesión posterior podía leer en el
  PR las cifras de los apartados y ajustar contra ellas. Esas cifras y su motivo se ven en
  la ficha de la sesión, en el escritorio. En la memoria, lo que el `juez` no pudo medir
  consta como «sin saber», no como rechazado.

### Qué pasa con el resultado

- **D8. Tres niveles de autonomía,** en un dial `analyst_autonomy`:

  | Nivel | Configuración (guías, modelos, diales) | Código |
  |---|---|---|
  | `propone` (de fábrica) | Al borrador de Configuración | PR abierto |
  | `aplica` | Se publica sola si pasa D9 | PR abierto |
  | `aplica-todo` | Se publica sola si pasa D9 | *Auto-merge* si pasa D9 y el CI |

- **D9. La puerta para aplicar.** `mejora` en vistos y en apartados, sin más trampas, con
  al menos cinco casos apartados cargados y con la base sin cambios desde la medida. Si
  falta algo, se queda en `propone` y dice qué falta.
  **Enmienda del 2026-12-31.** «La base sin cambios» se concreta así: `main` no ha tocado
  el grafo ni el examen, lo que midió el `juez` es la versión desplegada y nadie ha
  publicado después otro valor en lo que lee el grafo, tampoco si la propuesta es código.
  Una rama con código y ajustes a la vez no se aplica: solo se midieron juntos. «Otro
  valor» incluye el mismo dial que cambia la propuesta, y también `autonomy_policy`,
  `repo_profile` y `scope_ignore`, que el grafo lee aunque no sean de afinado.
- **D13. Nada que dé permisos se aplica solo.** Añadida el 2026-12-31. Una mejora de verdad
  podría traer dentro más autonomía o más tope para la siguiente. No se publican solos los
  diales que el `juez` no mide, ni los del analista. No se acepta solo un PR que toca
  `settings.py`, la configuración publicada, las migraciones, `web/`, las dependencias o
  cualquier ruta sin medir. «Medida» es una lista cerrada de módulos del grafo, sin
  `graph/build.py`: lleva la aprobación, los arreglos y la publicación. Y el *auto-merge* se pide solo si GitHub confirma que `main`
  exige un check: sin él, aceptaría el PR en el acto.
- **D10. Deshacer es un botón.** Una publicación automática queda en el historial de
  configuración con la sesión como autora. Volver a la revisión anterior es una acción del
  operador.
- **D11. Se lanza a mano, tras una medición que empeora, o cada noche.** Es un dial; de
  fábrica, a mano. El operador lanza, cancela y cambia los diales; el lector mira.
- **D12. Topes por sesión y por día,** de llamadas de medida y de tiempo. El lanzamiento
  manual pide `confirm: true`; el programado se autoriza al publicar su dial. Una sesión a
  la vez. Si el servicio se reinicia a mitad, queda `fallida` y no se repite sola.
  **Enmienda del 2026-12-31.** Una programada solo sale si en el tope del día cabe entera,
  con su `juez`. «Empeora» es que en la última medición del grafo empeoran más casos de los
  que mejoran, cada uno frente a su medida anterior. Las mediciones de una grabación
  candidata no cuentan, ni como última ni como anterior.

## Diseño

```mermaid
flowchart LR
    DESK["escritorio<br/>botón o programado"] --> WEB[web]
    WEB --> Q[("reviews:analyses")]
    Q --> AN
    subgraph AN["analista (contenedor propio)"]
        CL["Claude Code<br/>Bash · escritura · make"] <--> CLON[("clon del repo")]
    end
    CL -->|"clave de sesión"| GW["pasarela<br/>tope de gasto"]
    GW --> LLM["proveedor LLM"]
    AN -->|"rama comprobada"| J["juez<br/>harness de main"]
    H[("casos apartados")] --> J
    J --> GW
    J -->|veredicto| D{"nivel de<br/>autonomía"}
    D --> PR["PR en GitHub"]
    D --> CFG["Configuración<br/>borrador o publicada"]
```

### Una sesión

1. Actualiza el clon desde `main` y crea la rama `analista/<sesión>`.
2. Claude elige un nodo, escribe la hipótesis y la mide. Repite hasta tener una mejora
   fuera del ruido, quedarse sin ideas o agotar el presupuesto.
3. Corre `make ci` y escribe el informe de la skill.
4. El proceso comprueba la rama y la pasa al `juez`.
5. Según el nivel y la puerta, publica, deja el borrador o abre el PR con el veredicto
   del `juez`. Si nada mejoró, guarda lo probado y termina sin PR.

Las cifras del PR son las del `juez`. Las que mide Claude le sirven para iterar.

### El juez

El código de la rama no se fía: un proceso padre lee los apartados de la base y puntúa con
el código de `main`; un hijo sin privilegios, sin acceso a la base ni a git, corre el
grafo de la rama y devuelve hallazgos. Solo el padre escribe el veredicto.

### Pantallas

- **Medición:** «Mejorar con Claude», con nodo opcional y presupuesto.
- **Analista:** sesiones, pasos en directo, gasto contra el tope, cancelar, y el
  resultado con su tabla, su PR y «Deshacer».
- **Configuración:** nivel de autonomía, cuándo se lanza y topes.

### Cortes

1. **Sesión completa a mano:** servicio, pasarela, clon, rama y PR automático.
2. **Juez:** apartados en vivo, veredicto en el PR y propuesta en el borrador.
3. **Automático:** `aplica`, `aplica-todo`, deshacer y lanzamiento programado.
4. **Desde una review real,** con su propio diseño de privacidad.

## Requisitos de una persona

- **Proteger `main`** en GitHub. Hecho el 2026-12-27: solo por PR, con «Lint, tipado y
  tests» en verde, sin *force push* ni borrado, y también para administradores. Esto
  último es necesario porque el token de D3 actúa con una cuenta que administra
  el repo. No se exige aprobación de otra persona.
  El 2026-12-31 había desaparecido y se repuso con las mismas reglas, más la rama al día.
- **Crear el token de GitHub** del analista, aparte del de las reviews, y ponerlo en
  Despliegue → Arranque, que enseña sus cuatro últimos caracteres.
- **Escribir cinco casos apartados** (AF32 de la 088 pide al menos dos). Sin ellos D9 no se cumple y
  `aplica` se comporta como `propone`.

## Riesgos

- **Se aprende el examen.** Es lo que pasaría con más facilidad: con siete casos visibles
  y muchos intentos, alguna variante sale mejor por azar. Defensa: ruido, `juez` y
  apartados. Cinco apartados son una defensa débil; el mínimo de D9 tiene que crecer.
- **Repo público.** Todo lo que sube lo ve cualquiera. Defensa: D2, D3 y la comprobación
  de secretos antes del push. La sesión de Claude sí está a su alcance: es la que usa para
  funcionar, y la comprobación la busca por su valor.
- **Cupo compartido.** Usa la misma suscripción que el motor `claude`; una sesión larga
  puede dejar reviews aparcadas. Defensa: D12 y programarlo de noche.
- **Dependencias de terceros.** Con red puede instalar paquetes. No hay secretos de
  producción en el contenedor, y un cambio en los ficheros de dependencias nunca hace
  *auto-merge*.

## Criterios de hecho

- Con un clic, sin consola, una sesión termina en un PR con cambio, informe y tabla del
  `juez`, o en un «no he encontrado mejora» con lo que probó.
- Claude corre `make ci` y un examen en vivo dentro del contenedor sin pedir permiso.
- La pasarela corta en el tope aunque Claude insista. Test.
- Una rama con un secreto conocido no se sube, y una que toca el examen no se juzga. Tests.
- El entorno de Claude no lleva la clave del proveedor, el token de GitHub ni la dirección
  de la base de producción. Test.
- Con `aplica`, una mejora que pasa D9 queda publicada sin intervención y «Deshacer»
  restaura la revisión anterior. Sin apartados suficientes, no se publica.
- Hay un ADR con D1–D5 y D8–D9; los documentos vivos, la ayuda y `CONTEXT.md` describen el
  resultado; `make ci` en verde.

## Preguntas abiertas

Ninguna. Resueltas el 2026-12-27: se construyen los tres niveles de autonomía, con
`propone` de fábrica (D8), y aplicar solo exige cinco casos apartados (D9).
