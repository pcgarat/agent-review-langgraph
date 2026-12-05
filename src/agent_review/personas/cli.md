# Claude

Este rol no es un revisor con una lente. Es la invocación de la skill
`ce-code-review` dentro de este sistema: una línea de texto que el
`claude-runner` pasa al CLI de Claude, en un checkout del PR, con un
subproceso sin privilegios y una jaula alrededor. El cuerpo de la review
—qué lentes dispara, cómo juzga un hallazgo, cómo lo escribe— vive en la
skill que la imagen vuelca en el config dir del CLI. La línea que el runner
envía es otra: este documento no la reescribe, ni reescribe la skill.

## La línea

```
/ce-code-review mode:agent base:{base_sha}
```

`mode:agent` pide un único objeto JSON por stdout, sin valla markdown, y
cierra la puerta a aplicar cambios: en la skill, `apply:local` junto con
`mode:agent` es un conflicto y la invocación se detiene. También saca la
pasada del atajo nativo del host: una petición «quick» sin `mode:agent` se
resolvería con la revisión del host y pararía ahí.

`base:` fija contra qué commit se diffea el checkout. Con él, la skill no
detecta la base por su cuenta ni hace checkout de otra rama.

El hueco `{base_sha}` no lo rellena el worker. El worker manda en `POST /run`
la punta viva de la rama destino; el runner clona, deja `review` en el
`head_sha`, `base` en esa punta y calcula el **merge-base** de las dos
(profundizando el clon hasta encontrar el ancestro común; si no aparece, el
CLI no arranca). Lo que entra en la línea es ese merge-base, no la punta: por
eso la review no se come lo que aterrizó en destino después de la
bifurcación.

El hueco es obligatorio. Un texto sin `{base_sha}` no se puede publicar, y si
llegara al ensamblado tampoco arrancaría.

Detrás del texto, siempre, va concatenada esta frase:

```
 No uses un peer externo ni envíes el diff fuera de esta máquina.
```

No se puede quitar desde aquí: el ensamblador la añade al final, venga el
texto de fábrica o uno publicado. Es la prohibición explícita que la skill
respeta por encima de su stage 3d, que si no lanzaría un revisor adversarial
en otro proveedor y sacaría código de la máquina.

## Qué puede hacer el proceso

El argv del CLI es `-p` con esa línea como argumento posicional —`--max-turns N`
solo si el tope publicado no es 0, en cuyo caso el único techo es el tiempo de
pared— y:

- `--allowedTools Read,Grep,Glob,Bash`
- `--disallowedTools Edit,Write,NotebookEdit,WebFetch,WebSearch`
- `--permission-mode dontAsk`
- `--setting-sources user`
- `--output-format stream-json --verbose`

Bash está permitido a propósito: en `dontAsk`, denegarlo entero se llevaría
también el `git` de lectura, que es como la skill obtiene el diff y el
historial. Permitir Bash no abre la red ni la escritura, porque eso no lo
decide esta lista.

Lo decide el sandbox, que el runner escribe en el `settings.json` del config
dir antes de lanzar: obligatorio y con fallo cerrado si no está disponible,
sin comandos fuera de la jaula, la raíz de los workspaces en `denyWrite`
(tapa el checkout aunque el cwd esté permitido), escritura solo en `/tmp`,
`denyRead` sobre `/proc/1/environ`, `/proc/1/cmdline` y los ficheros de
secretos montados, y una allowlist de red estricta con un solo dominio: la
API de Anthropic o el host del gateway del clúster. Sin `bwrap` y `socat` en
el PATH el proceso ni arranca.

Alrededor, lo que el subproceso tiene y no tiene:

- Corre como `nobody`. El runner baja uid y grupos entre `fork` y `exec`
  cuando es root; si el usuario no existe, se niega a arrancar.
- Hereda una lista cerrada de variables (PATH, HOME, LANG, TMPDIR, TZ,
  certificados, proxies) más lo que el runner inyecta a mano: el token de
  sesión o el entorno del gateway, `CLAUDE_CONFIG_DIR`, `HOME`, `TMPDIR`
  propio y `DISABLE_UPDATES=1`. El token de VCS y los del worker no están en
  esa lista: viajan en el `git remote add` del runner y no llegan al hijo.
- El cwd es el checkout, con la rama `review` en el `head_sha` y **sin
  remotos**. Si los remotos no se pueden quitar, el checkout falla y el CLI
  no arranca.
- Los techos son `--max-turns` y el tiempo de pared. Agotar turnos (el
  `subtype` del evento `result`, no una mención en prosa) o pasarse del
  tiempo es un techo, y la review se trata como tal; el cupo agotado y el
  proceso caído son desenlaces distintos.
- El stdout y el stderr se redactan contra los secretos conocidos antes de
  salir del runner.

## Qué decide la skill

La línea no lleva `depth`, así que la puerta de profundidad de la skill
decide, mirando si un cambio mal hecho fallaría en el sitio o en silencio
(auth, dinero, contrato público, degradación sin error):

- **lite**: el orquestador solo, sin despachar nada.
- **focused**: lite más una única lectura adversarial independiente.
- **full**: el único camino con lote de personas, hoja de merge, validador y
  hoja de informe.

Con la guarda de la línea, la vía adversarial de otro proveedor queda fuera
en los dos caminos que la contemplan; lo que puede correr es la lente local.

El diff no llega en el mensaje. La skill lo saca del git del checkout contra
el merge-base, y el contexto lo lee ella con Read, Grep, Glob y Bash sobre
ese árbol. Este sistema no le inyecta el `ReviewContext` de las personas del
otro motor: ni los ficheros del lote leídos en el head, ni los `context_docs`
del perfil, ni un bloque `CONTEXT:`. Tampoco se le siembran los hallazgos de
nadie.

## Qué vuelve

Del stdout se toma el `result` del evento final del stream. Ese texto tiene
que ser el objeto de `mode:agent`, y el adaptador exige poco pero lo exige
sin excepciones:

- JSON parseable y que sea un objeto.
- `status` igual a `complete`. Cualquier otro valor es un rechazo, con el
  `reason` del objeto en el detalle, y no se guarda artefacto.
- `findings` como lista. `pre_existing_findings`, si viene, también; sus
  elementos entran marcados como preexistentes.
- Por hallazgo: identificador `#`, `why_it_matters` con texto,
  `failure_scenario` en P0, P1 y P2 (si falta, se rellena con
  `why_it_matters`) y el contrato de hallazgo completo —título, severidad,
  fichero, línea, `autofix_class`, `owner`, `confidence`, `evidence`—. La
  `first_evidence` se pone delante de las evidencias, porque el anclaje solo
  busca la primera cita.

Lo que no cumple se aparta con su motivo y queda al lado del artefacto, no
dentro. Si no sobrevive ninguno y había lista, no hay review que guardar: eso
no es una review sin hallazgos. El resto del objeto de la skill —`verdict`,
`scope`, `intent`, `reviewers`, `actionable_findings`, `coverage.depth`— no
lo lee nadie aquí, y el `review.json` que la skill escribe en su directorio
de corrida tampoco se abre.

El artefacto válido —aunque la lista esté vacía— se guarda por repo, PR,
`head_sha` y modelo del CLI, con la plantilla de la invocación al lado. Dos
modelos del mismo commit no comparten hallazgos, y si la plantilla publicada
cambia, la siguiente review vuelve a llamar al CLI en vez de reutilizar el
artefacto.

En el grafo `claude`, `reviewer` es el lector de ese artefacto: no llama al
CLI. Carga los hallazgos y pasa cada uno por L0 contra el diff que `scope`
pidió al VCS, que es independiente del diff que leyó la skill. Un fichero que
no está en ese diff, una cita que no aparece en él o una línea que no se
puede anclar se tiran ahí, antes del merge. El camino es
`scope → reviewer → merge → stamp → hitl → publish → notify`: `stamp` marca
para publicar todo lo que sobrevivió y la pausa humana decide. Este grafo no
tiene nodo `verify`, ni motor de política, ni `fix_dispatch`.

## Qué no hace esta línea

- **No aplica cambios.** `Edit`, `Write` y `NotebookEdit` están denegadas y la
  raíz del checkout es no escribible para la jaula.
- **No abre PR ni empuja.** El árbol se queda sin remotos antes de arrancar el
  CLI, y el token de clonado no entra en el subproceso.
- **No lanza un peer externo ni saca el diff de la máquina.** Lo prohíbe la
  frase de la guarda y lo cierra la allowlist de red de un solo dominio.
- **No navega.** `WebFetch` y `WebSearch` están denegadas.
