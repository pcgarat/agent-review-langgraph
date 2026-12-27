Última modificación: 2026-12-27 | Creado: 2026-12-27

# Tareas — Un asistente que conoce el proyecto entero (091)

> Lista de la [spec](spec.md) y el [plan](plan.md). Marcar `[x]` en el commit que
> cierra cada tarea, con los documentos vivos que toque.

## Bloque A — sabe y explica, por consola

- [ ] **AS1** Corpus: la lista de rutas que entran, con su clase de fuente. Test de que no
      entra nada de `secrets/`, `data/`, `var/` ni un `.env`.
- [ ] **AS2** Troceado: markdown por apartado, Python por función y clase, TypeScript por
      rangos, con ruta, líneas, estado y fecha.
- [ ] **AS3** Índice SQLite FTS5 sin distinguir tildes, con `code_digest`, y las
      herramientas `buscar` y `leer`. El orden pesa la clase de fuente.
- [ ] **AS4** `mapa.yaml` del sistema y `CONTEXT.md` como base fija. Test de que cada ruta
      del mapa existe.
- [ ] **AS5** Bucle sobre `LlmPort`: topes de turnos y de lectura, citas, contenido ajeno
      delimitado como dato, y las instrucciones de cómo explicar (D5, D7–D11).
- [ ] **AS6** Banco de unas 60 preguntas en `tests/asistente/preguntas.yaml`: las seis
      clases, al menos diez de mejorar el grafo, decisiones sustituidas, mejoras engañosas,
      vocabulario de fuera y preguntas sin respuesta.
- [ ] **AS7** Órdenes de consola para hacer una pregunta y para correr el banco. Avisan
      antes de gastar y anotan tokens y tiempo.
- [ ] **AS8** *(humana)* Leer las respuestas del banco y decidir modelo. Si no se
      entienden, vuelta a AS3–AS5.

**Checkpoint A.** «¿Cómo funcionan las evaluaciones?» se responde por consola al nivel de
la referencia de la spec, con el visto bueno de una persona.

## Bloque B — datos vivos

- [ ] **AS9** Migración: `panel_sessions` admite un rol menor que el de la cuenta y una
      caducidad corta. El rol efectivo es el menor. Tests con los dos almacenes.
- [ ] **AS10** Endpoint de lectura con el catálogo de diales: sección, explicación, valor
      publicado y de fábrica, y qué servicio hay que reiniciar.
- [ ] **AS11** Herramientas de evaluaciones: lista, medición, comparación y casos, con los
      totales ya calculados.
- [ ] **AS12** Herramientas de diales y de reviews: estado, histórico y ficha por
      apartados.
- [ ] **AS13** Interpretar la salida pegada de `make eval-barrido` y `make eval-examen`,
      con preguntas propias en el banco.
- [ ] **AS14** Test que recorre las rutas de comando de `web` con la sesión del asistente:
      todas responden `403`.

**Checkpoint B.** Explica una medición y una review reales, y no puede ejecutar nada.

## Bloque C — servicio

- [ ] **AS15** ADR-0082: el asistente es un servicio aparte, con sesión de lector y el
      corpus dentro de su imagen.
- [ ] **AS16** Diales: modelo del asistente, tope por pregunta y tope por usuario y día,
      fuera de `ROLES`.
- [ ] **AS17** Servicio `asistente`: recibe la pregunta con su bearer, emite pasos y
      respuesta por SSE y devuelve el gasto. Sin modelo publicado, lo dice.
- [ ] **AS18** API en `web`: preguntar, leer y borrar la conversación. Redis por usuario,
      con caducidad y contador de gasto.
- [ ] **AS19** Etapa del `Dockerfile` con el índice, servicio en compose, su sitio en
      Servidores y su secreto en el contrato. Test de compose: solo `LLM_API_KEY` y su
      bearer; `docs` no llega a las demás imágenes.

**Checkpoint C.** `make up` lo levanta y una pregunta por la API responde.

## Bloque D — panel

- [ ] **AS20** Pestaña Asistente y su botón, con conversación, pasos en directo, errores y
      preguntas de ejemplo según la pantalla.
- [ ] **AS21** Contexto: la pestaña activa y su identificador, visible y descartable.
- [ ] **AS22** Las fuentes abren la medición, la review, el dial o un visor del fragmento.
      Sin HTML crudo ni imágenes externas.
- [ ] **AS23** *(humana)* Alguien que no conoce el proyecto lo prueba y puntúa si lo
      entiende y si sabría qué hacer después.

**Checkpoint D.** Corte 1 terminado, con `make ci` en verde y el banco anotado.

## Bloque E — ayuda nueva

- [x] **AS24** Página «Cómo funcionan las evaluaciones y cómo mejoran el grafo», desde la
      respuesta de referencia de la spec.
- [ ] **AS25** Sección «Cómo funciona»: la review de principio a fin, los revisores, el
      verificador, la política y la pausa.
- [x] **AS26** Reescribir Evaluaciones: menos páginas, por lo que se quiere hacer y no por
      pantalla. El glosario se queda en definiciones cortas, que alimentan los tooltips.
- [ ] **AS27** *(humana)* Leerla y aprobarla. Después, la ayuda sube de autoridad en el
      corpus (D6).

**Checkpoint E.** Una persona da por buena la ayuda nueva.

## Bloque F — propone diales

- [ ] **AS28** Validar un cambio de diales sin guardarlo, con las reglas de publicar.
- [ ] **AS29** Herramienta `proponer_diales` y su tarjeta: actual, propuesto, motivo y qué
      se pierde.
- [ ] **AS30** «Llevar al borrador», sin pisar lo que la persona ya tenía editado.

**Checkpoint F.** Nada cambia en lo publicado hasta pulsar «Publicar».

## Bloque G — propone medidas

- [ ] **AS31** Estimar una medida sin encolarla, con permiso de lector.
- [ ] **AS32** Herramienta `proponer_medida`, su tarjeta y el formulario Medir relleno.

**Checkpoint G.** Una medida que gasta sigue pidiendo la confirmación de hoy.

## Bloque H — barrido y examen desde el escritorio

- [ ] **AS33** Escribir el diseño en la spec (cola, permisos, gasto, dónde vive la
      candidata) y pedir su aprobación. Las tareas de código salen de ahí.

**Checkpoint H.** Diseño aprobado.

## Bloque I — cierre

- [ ] **AS34** Revisar que `CONTEXT.md`, los documentos vivos y las reglas de mantenimiento
      describen el resultado. Spec a `implementada`.
