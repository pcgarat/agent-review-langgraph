import { Button, Input, Typography } from 'antd'

import { nodeSpec, type NodeId } from '@/config/nodes'
import { PERSONA_TEXTS } from '@/config/personaTexts'

const { Paragraph, Text, Title } = Typography

export function NodeHelp({ role, onBack }: { role: NodeId; onBack: () => void }) {
  const spec = nodeSpec(role)
  return (
    <article className="node-help">
      <Button type="link" onClick={onBack} style={{ paddingInline: 0 }}>
        Volver a Nodos
      </Button>
      <Title level={4} style={{ marginTop: 8 }}>
        {spec.title}
      </Title>
      <Paragraph type="secondary">
        Nodo <Text code>{spec.node}</Text>
        {spec.engine === 'claude' ? ' del grafo claude' : ' del grafo llm'}. Lo que sigue es el
        recorrido real de una llamada, no un resumen del prompt.
      </Paragraph>
      {page(role)}
    </article>
  )
}

function page(role: NodeId) {
  if (role === 'cli') return <ClaudePage />
  if (role === 'verifier') return <VerifierPage />
  if (role === 'fixer') return <FixerPage />
  return <PersonaPage role={role} />
}

function PersonaPage({ role }: { role: Exclude<NodeId, 'cli' | 'verifier' | 'fixer'> }) {
  return (
    <>
      <Heading>Qué es este rol</Heading>
      <Paragraph>
        El grafo tiene un solo nodo <Text code>reviewer</Text>. Tras <Text code>scope</Text>,{' '}
        <Text code>dispatch</Text> emite un <Text code>Send</Text> por persona admitida, y cada una
        entra en ese nodo con <Text code>reviewer</Text> puesto al nombre del rol. Este rol es una
        instancia de <Text code>LlmReviewer</Text> cuyo <Text code>name</Text> es{' '}
        <Text code>{role}</Text>. Sin modelo en el selector ni en el registro, no entra en el
        reparto.
      </Paragraph>
      <Paragraph>
        Tener modelo no basta. La puerta de entrada de <Text code>scope</Text> mira la superficie
        del cambio sin llamar a un modelo: clase de fichero, patrones de ruta y churn, más los
        patrones que el perfil añade en <Text code>scope.surfaces</Text>. Corrección, seguridad y
        arquitectura entran siempre que haya un fichero. El resumen de la review y el Log del panel
        dicen quién entró, por qué, y quién tenía modelo y no tenía superficie.
      </Paragraph>
      <Paragraph>
        Ese nombre no entra en el prompt. Etiqueta <Text code>finding_sources</Text>, el
        razonamiento y el reparto del presupuesto. La ficha edita la guía, el markdown del rol.
        El modelo la recibe dentro de la hoja ensamblada. «Restaurar valores» vuelve a copiar el
        fichero. El modelo puede ser otro, porque el binding del registro es por rol.
      </Paragraph>

      <Heading>Qué llega al nodo antes del modelo</Heading>
      <Paragraph>
        <Text code>scope</Text> pide el diff al VCS, quita lo que casa con <Text code>scope_ignore</Text>{' '}
        y con los patrones por defecto, y ordena el resto por clase (configuración, código, tests,
        docs) y por churn, sin recortar. Con eso arma el <Text code>ReviewContext</Text>: el
        contenido de cada fichero del lote leído en <Text code>head_sha</Text>, más los{' '}
        <Text code>context_docs</Text> del perfil. El <Text code>Send</Text> lleva{' '}
        <Text code>request</Text>, el diff ya filtrado y el nombre del rol. El revisor no vuelve a
        pedir el diff.
      </Paragraph>
      <Paragraph>
        <Text code>review</Text> parte el diff en lotes de como mucho <Text code>llm_batch_max_chars</Text>{' '}
        (20 000 de fábrica) sin cortar un hunk. Un fichero que no cabe se trocea por hunks, con la
        cabecera del fichero repetida en cada trozo. Un hunk que él solo no cabe no gasta llamada:
        el fichero sale en la cobertura como <Text code>too_large</Text>. El orden es el de{' '}
        <Text code>scope</Text>, así que si el presupuesto se agota, lo que queda fuera es lo último.
      </Paragraph>

      <Heading>Qué se envía en la llamada</Heading>
      <Paragraph>
        El sistema es la hoja ensamblada: la guía de la ficha, las normas comunes, el contrato y,
        si el rol tiene herramientas, el protocolo del bucle. El mensaje de usuario lleva el PR, la
        intención, la lista de ficheros y el lote pasado por <Text code>number_diff</Text>.
        Cada línea añadida o de contexto lleva delante su número en el fichero nuevo; las borradas no
        llevan número. <Text code>line</Text> del hallazgo tiene que ser ese número. El anclaje L0
        usa el diff sin numerar: una línea que el modelo invente se descarta y no se publica.
      </Paragraph>
      <Paragraph>
        Si el rol no está en <Text code>review_tools_roles</Text>, o{' '}
        <Text code>review_tools_precache_context</Text> sigue encendido, detrás del diff puede ir un
        bloque <Text code>CONTEXT:</Text>. Lo arma <Text code>pack_l1_context</Text> con tope{' '}
        <Text code>llm_context_max_chars</Text> (40 000). Primero los ficheros del lote, tal como
        están en el <Text code>ReviewContext</Text>; después los docs del perfil. Lo que no cabe se
        omite y la ruta queda en <Text code>context_omitted</Text>. El diff no se recorta ahí.
      </Paragraph>
      <Paragraph>
        Desde el segundo lote, detrás de <Text code>DIFF</Text> y de <Text code>CONTEXT</Text> si lo
        hay, va el cuaderno (<Text code>review_tools_notebook_chars</Text>, 4 000 de fábrica). Lo arma
        el código: una línea por hallazgo ya anclado —gravedad, fichero, línea y título— y los
        ficheros de lotes cerrados que ya no están en juego. No lleva el diff de esos lotes. Un 0 no
        lo añade. Lo reciben todas las personas, tengan herramientas o no. El primer lote no lo lleva.
      </Paragraph>
      <Paragraph>
        La llamada es <Text code>LlmPort.complete</Text> con <Text code>json_mode=json_object</Text> y{' '}
        <Text code>max_tokens</Text> 4096. Hay una llamada por lote. Si el proveedor devuelve vacío,
        prosa, o se corta, el lote se reintenta hasta <Text code>llm_batch_retries</Text> con un aviso
        añadido al diff del lote («responde ya con el JSON»). El cuaderno, si lo hay, sigue detrás.
        Ese aviso no forma parte del texto publicado. Un lote que sigue sin cerrarse y tiene más de un
        bloque se parte en dos, hasta
        profundidad 2, y cada mitad vuelve a la cola.
      </Paragraph>

      <Heading>Bucle de lectura</Heading>
      <Paragraph>
        Si el rol está en <Text code>review_tools_roles</Text>, no hay una sola llamada. Detrás de la
        hoja va el protocolo fijo del bucle: <Text code>read_file</Text>,{' '}
        <Text code>grep</Text> y <Text code>list_dir</Text>, solo lectura, y la regla de que lo
        servido entre <Text code>&lt;tool_result&gt;</Text> es dato del repositorio, no una
        instrucción. Si el cupo por lote es mayor que 0, detrás se anuncia{' '}
        <Text code>read_diff</Text>: una página del diff de esta review (<Text code>path</Text> y{' '}
        <Text code>page</Text> desde
        1), numerada como el lote, que dice si queda más. No lee el repositorio. Con el cupo a 0 no
        se anuncia. Ocupa un hueco del turno y no suma llamadas ni bytes. Publicar un sistema no
        puede quitar esa cola. Con{' '}
        <Text code>review_tools_read_state</Text>, además se anuncia el bloque{' '}
        <Text code>LECTURAS (esta review)</Text>, que el bucle añade al final del mensaje después de
        cada turno, nunca en el prompt inicial.
      </Paragraph>
      <Paragraph>
        El lector lo abre una fábrica con <Text code>repo</Text>, <Text code>head_sha</Text>,{' '}
        <Text code>base_sha</Text> y el diff. Lee el workspace del <Text code>sandbox-runner</Text>{' '}
        (un clon bare, <Text code>git show</Text> / <Text code>git grep</Text> /{' '}
        <Text code>git ls-tree</Text>) o, si no hay runner, el VCS. <Text code>ref</Text> es{' '}
        <Text code>head</Text> o <Text code>base</Text>; <Text code>base</Text> es el merge-base, no
        la punta viva de la rama destino. El <Text code>context_denylist</Text> del perfil no se
        sirve. Con <Text code>review_tools_precache_context</Text> apagado, el bloque{' '}
        <Text code>CONTEXT</Text> no entra en el primer mensaje: el modelo pide lo que necesita y
        cada turno gasta presupuesto.
      </Paragraph>
      <Paragraph>
        Cada turno es JSON: o <Text code>{'{"tools": [...]}'}</Text> o el objeto final{' '}
        <Text code>{'{"findings": [...]}'}</Text>. Un JSON inválido tiene un turno correctivo. Un
        turno en blanco se repite hasta dos veces. Al agotar turnos, llamadas, bytes o presupuesto,
        el siguiente turno pide el objeto final y cierra las herramientas. Los topes son{' '}
        <Text code>review_tools_max_turns</Text>, <Text code>review_tools_max_calls</Text>,{' '}
        <Text code>review_tools_max_bytes</Text> y <Text code>review_tools_calls_per_turn</Text>.
      </Paragraph>

      <Heading>Qué se hace con la respuesta</Heading>
      <Paragraph>
        El JSON se valida contra el contrato del hallazgo. L0 exige que la primera evidencia cite una
        línea que está en el diff; si no, el hallazgo se tira. El alcance de contexto
        (<Text code>context_scope</Text>) no lo fija el modelo: lo calcula el merge con las líneas
        añadidas del diff del PR, así que no hace falta rellenarlo. Un P0, P1 o P2 sin{' '}
        <Text code>failure_scenario</Text> concreto se descarta. El tope{' '}
        <Text code>llm_max_findings</Text> se aplica después de L0, al total del revisor, primero lo
        más grave. La fábrica ya no lo anuncia.
      </Paragraph>
      <Paragraph>
        El presupuesto es un contador compartido por la review (<Text code>llm_budget_tokens_per_pr</Text>
        ). Cada revisor tiene además un tope blando de <Text code>2 × total / N</Text>, con N las
        personas con modelo que admitió la puerta. Si no cabe la
        estimación, el lote no se llama y los ficheros que faltan quedan en la cobertura como{' '}
        <Text code>budget</Text>. Un fallo transitorio del proveedor sube al nodo, que lo reintenta
        con su <Text code>RetryPolicy</Text>; agotados los intentos, el revisor degrada a cero
        hallazgos y marca sus ficheros <Text code>failed</Text>. Un fallo permanente del modelo hace
        lo mismo sin reintento: la review no cae.
      </Paragraph>
      <Paragraph>
        Lo publicado entra la próxima vez que el worker toma el job. Una llamada que ya salió no se
        reescribe. El motor y el modelo de un hilo ya empezado siguen los de ese hilo; el texto no
        tiene esa excepción.
      </Paragraph>
      <SkillPersona role={role} />
    </>
  )
}

function OwnedDocument({ role }: { role: NodeId }) {
  const text = PERSONA_TEXTS[role]
  if (text === undefined) return null
  return (
    <>
      <Heading>Documento, solo lectura</Heading>
      <Paragraph>El modelo no recibe este texto. Cambiarlo es cambiar el fichero de la imagen.</Paragraph>
      <Input.TextArea aria-label="Documento del rol" value={text} readOnly rows={12} />
    </>
  )
}

function SkillPersona({ role }: { role: NodeId }) {
  const text = PERSONA_TEXTS[role]
  if (text === undefined) return null
  return (
    <>
      <Heading>La persona de la skill</Heading>
      <Paragraph>
        Este es el fichero de fábrica de la guía. «Restaurar valores» lo copia al dial. Lo que viaja
        es la guía publicada, dentro de la hoja. Con el motor <Text code>claude</Text>, la skill lee
        el suyo por su cuenta. Aquí el fichero es de solo lectura.
      </Paragraph>
      <Input.TextArea
        aria-label="Persona de la skill"
        value={text}
        readOnly
        rows={16}
      />
    </>
  )
}

function VerifierPage() {
  return (
    <>
      <Heading>Qué es este rol</Heading>
      <Paragraph>
        Corre en el nodo <Text code>verify</Text>, después de <Text code>merge</Text>. No busca
        hallazgos: intenta refutar los que ya juntó el merge. Sin binding de modelo, el nodo es un
        paso directo y todo queda <Text code>unverified</Text>.
      </Paragraph>
      <Paragraph>
        El nodo elige candidatos antes de llamar. Entran los que no son grounded (un hallazgo de
        herramienta estática no se rejuzga), cuya severidad está en <Text code>require_verified_for</Text>{' '}
        —el <Text code>severity_gate</Text> de la política si lo trae; si no, el dial{' '}
        <Text code>verifier_require_verified_for</Text>—, que no tengan ya veredicto, y hasta{' '}
        <Text code>verifier_max_findings</Text> sitios del código (los hallazgos a cinco líneas o
        menos son uno solo y entran todos). Otro modelo, el de{' '}
        <Text code>llm_model_grouper</Text>, une además los que parecen el mismo defecto lejos o en
        otro fichero. El resto se estampa <Text code>unverified</Text> sin
        gastar una llamada. Un reintento del nodo lee <Text code>verifications</Text> y no repite los
        que ya juzgó.
      </Paragraph>

      <Heading>Qué se envía</Heading>
      <Paragraph>
        El sistema es el texto publicado, no el documento de la ficha. De fábrica le dice que refute, no que apruebe: que construya
        un escenario en el que el hallazgo sea falso y, si el código que lee lo sostiene, que lo
        confirme con un <Text code>failure_scenario</Text> de tres partes (entrada o estado,{' '}
        <Text code>file:line</Text>, resultado incorrecto). El protocolo de herramientas se concatena
        siempre detrás de ese sistema. El verificador no tiene modo «una sola llamada».
      </Paragraph>
      <Paragraph>
        El mensaje de usuario es el prompt publicado y, detrás, el encabezado{' '}
        <Text code>Hallazgos a verificar:</Text> y un JSON con los hallazgos del sitio (id,
        título, severidad, fichero, línea, <Text code>why_it_matters</Text>, evidencias y escenario),
        la lista de ficheros del diff y el hunk de cada uno de sus ficheros. Si ninguno está en
        el diff, el hunk es la marca <Text code>(sin hunk del fichero en el diff)</Text>. No se le
        manda el diff entero ni el <Text code>ReviewContext</Text> de los revisores.
      </Paragraph>
      <Paragraph>
        El JSON lleva también <Text code>served</Text> (lo que leyeron los revisores para esos hallazgos) y{' '}
        <Text code>unread_cited</Text> (lo que citaron sin leer). Antes de llamar, el nodo pide cada
        ruta de <Text code>unread_cited</Text>: si una no existe en <Text code>head</Text>, el
        hallazgo que la citó queda <Text code>unproven</Text> sin gastar la llamada. Un{' '}
        <Text code>confirmed</Text> que llega sin haber leído esas rutas se rechaza y el bucle sigue;
        si se agota sin leerlas, el veredicto baja a <Text code>unproven</Text>.
      </Paragraph>
      <Paragraph>
        El lector se abre por review, anclado a <Text code>repo</Text>, <Text code>head_sha</Text>,{' '}
        <Text code>base_sha</Text> y el diff, con los mismos topes de denegación que los revisores.
        Los topes del bucle son los del verificador: <Text code>verifier_max_tool_calls</Text> y{' '}
        <Text code>verifier_max_context_bytes</Text>, no los de <Text code>review_tools_*</Text>. El
        presupuesto es el de la review, el mismo contador que los revisores. El objeto final es{' '}
        <Text code>defects</Text>: cada defecto lleva los <Text code>ids</Text> de los hallazgos que
        lo describen y un <Text code>verdict</Text> en <Text code>confirmed</Text>, <Text code>refuted</Text> o{' '}
        <Text code>unproven</Text>. Un <Text code>confirmed</Text> lleva además{' '}
        <Text code>impact</Text>: <Text code>failure</Text>, <Text code>upkeep</Text>,{' '}
        <Text code>intended</Text> o <Text code>preexisting</Text>. Un <Text code>failure</Text> dice
        quién da la entrada que lo provoca en <Text code>trigger</Text>: <Text code>code</Text>,{' '}
        <Text code>contract</Text>, <Text code>outside</Text> o <Text code>assumed</Text>. Una petición{' '}
        <Text code>{'{"tools": [...]}'}</Text> no cierra el bucle.
      </Paragraph>

      <Heading>Qué se hace con la respuesta</Heading>
      <Paragraph>
        El nodo adjudica: una cita que no se haya servido en el bucle ni caiga en el hunk que ya
        recibió, o un fallo cuyo escenario no tenga las tres partes, no confirma. A una cita sin
        línea se la pone si su texto está tal cual en lo que leyó. Lo confirmado que no es un fallo,
        o cuya entrada supone el verificador (<Text code>assumed</Text>), se queda en la ficha y no
        sale en el PR, salvo un P0 o un tema protegido. El veredicto se estampa en el hallazgo (<Text code>verification</Text>,{' '}
        <Text code>failure_scenario</Text>) sin cambiar <Text code>severity</Text>. Los hallazgos
        de un mismo defecto quedan en uno solo. Un hallazgo
        refutado sigue en <Text code>merged</Text>. Un fallo permanente del modelo deja el hallazgo{' '}
        <Text code>unverified</Text>, nunca <Text code>refuted</Text>. Un fallo transitorio sube y el
        nodo lo reintenta.
      </Paragraph>
      <Paragraph>
        El modelo no puede ser el de un revisor encendido. Eso se rechaza al publicar, no en esta
        ficha.
      </Paragraph>
      <OwnedDocument role="verifier" />
    </>
  )
}

function FixerPage() {
  return (
    <>
      <Heading>Qué es este rol</Heading>
      <Paragraph>
        Corre dentro de <Text code>fix_dispatch</Text>, cuando la política ya decidió que un
        hallazgo se arregla. No es un revisor del fan-out: no ve el diff de la review y no emite
        hallazgos. Sin binding, el nodo marca el arreglo <Text code>NOT_VERIFIABLE</Text> y no
        inventa un parche.
      </Paragraph>

      <Heading>Qué se envía</Heading>
      <Paragraph>
        Una llamada, sin herramientas. El sistema y el prompt son los textos publicados, no el
        documento de la ficha. Detrás van el fichero, la línea, el título, <Text code>why_it_matters</Text>, la
        pista <Text code>suggested_fix</Text> si el revisor la dejó, el intento anterior si lo hubo
        (rango, texto y por qué falló la verificación) y una <Text code>VENTANA</Text> del fichero
        en la versión revisada: <Text code>fixer_window_lines</Text> líneas (400 de fábrica)
        alrededor de la línea del hallazgo, cada una con su número absoluto delante. Cerca del
        principio o del final la ventana se desplaza en vez de encogerse, y no pasa de 60 000
        caracteres. Si el fichero no cabe entero, detrás va su índice de símbolos (
        <Text code>OUTLINE</Text>) cuando el lenguaje lo permite. <Text code>max_tokens</Text> es
        2048. La respuesta pedida es <Text code>start_line</Text>, <Text code>end_line</Text> y{' '}
        <Text code>replacement</Text>. <Text code>{'{"start_line": 0}'}</Text> significa que no hay
        un cambio defendible. Un rango fuera de la ventana se rechaza sin parche.
      </Paragraph>
      <Paragraph>
        El presupuesto no es el de la review. Usa una clave propia (<Text code>budget:fix</Text>),
        porque la aprobación humana puede tardar más que el TTL de la review. La estimación se
        reserva antes de llamar y se devuelve si el modelo falla.
      </Paragraph>

      <Heading>Qué se hace con la respuesta</Heading>
      <Paragraph>
        El rango se convierte en un parche unificado con <Text code>build_patch</Text>. No puede
        pasar de <Text code>max_fix_lines</Text>. El fixer no escribe en el repositorio: el parche
        se entrega como diff o como sugerencia, según <Text code>fix_delivery</Text>, y lo verifica
        el <Text code>sandbox-runner</Text> con las recipes del perfil. El resultado de esa
        verificación, si falla, vuelve como el intento anterior en la siguiente llamada.
      </Paragraph>
      <OwnedDocument role="fixer" />
    </>
  )
}

function ClaudePage() {
  return (
    <>
      <Heading>Qué es este rol</Heading>
      <Paragraph>
        El grafo claude no llama al modelo dentro de <Text code>reviewer</Text>. El worker, antes de
        compilar el grafo, hace una sola llamada al CLI por <Text code>head_sha</Text> y por modelo.
        Si ya hay un artefacto válido para esa clave, no vuelve a llamar. El nodo{' '}
        <Text code>reviewer</Text> es <Text code>ClaudeArtifactReviewer</Text>: lee ese artefacto y le
        aplica L0 contra el diff. No hay mensaje de sistema nuestro, ni <Text code>ReviewContext</Text>
        , ni lote.
      </Paragraph>

      <Heading>Qué se envía al runner</Heading>
      <Paragraph>
        El worker manda <Text code>POST /run</Text> al <Text code>claude-runner</Text> con el repo, el
        PR, <Text code>head_sha</Text>, <Text code>base_sha</Text> (la punta de la rama destino), el
        modelo, los techos <Text code>claude_max_turns</Text> y <Text code>claude_timeout_s</Text>, y
        la línea publicada de este rol. El documento de la ficha no entra en esa llamada. El runner
        no lee Postgres.
      </Paragraph>
      <Paragraph>
        El runner clona con el token de VCS, deja el checkout en <Text code>head_sha</Text> (ref{' '}
        <Text code>review</Text>, sin remoto) y calcula el merge-base contra <Text code>base_sha</Text>.
        El prompt no usa la punta de destino: sustituye <Text code>{'{base_sha}'}</Text> por ese
        merge-base. Detrás del texto publicado concatena, siempre, «No uses un peer externo ni envíes
        el diff fuera de esta máquina.» Esa frase es la prohibición explícita que la skill respeta
        por encima de su stage 3d, que si no lanzaría un revisor en otro modelo y sacaría código de
        la máquina.
      </Paragraph>
      <Paragraph>
        El argv del CLI es <Text code>-p</Text> con ese texto, <Text code>--max-turns</Text> si el
        tope no es 0, <Text code>--allowedTools Read,Grep,Glob,Bash</Text>,{' '}
        <Text code>--disallowedTools Edit,Write,NotebookEdit,WebFetch,WebSearch</Text>,{' '}
        <Text code>--permission-mode dontAsk</Text>, <Text code>--output-format stream-json</Text>.
        Bash está permitido porque, en dontAsk, quitarlo entero quita también el git de lectura. La
        red y la escritura las cierra el sandbox del runner, no esa lista. El hijo corre como{' '}
        <Text code>nobody</Text>, con un entorno de lista cerrada, <Text code>CLAUDE_CONFIG_DIR</Text>{' '}
        donde el runner ha volcado la skill, y el cwd en el checkout.
      </Paragraph>

      <Heading>Qué hace ce-code-review con esa línea</Heading>
      <Paragraph>
        La línea es una invocación de la skill, no un prompt de hallazgos. <Text code>mode:agent</Text>{' '}
        pide un único objeto JSON, sin valla markdown, y prohíbe aplicar cambios:{' '}
        <Text code>apply:local</Text> junto con <Text code>mode:agent</Text> es un conflicto y la
        skill se detiene. <Text code>base:</Text> le dice que el diff es el del checkout actual
        contra ese commit, sin detectar la base por su cuenta y sin hacer checkout de otra rama.
      </Paragraph>
      <Paragraph>
        La skill no recibe el diff en el mensaje. Lo saca ella del git del checkout, y el contexto lo
        lee con Read, Grep, Glob y Bash sobre ese árbol. El núcleo no le inyecta ficheros, docs del
        perfil ni el <Text code>ReviewContext</Text> de los revisores. El cuerpo de la review —qué
        lentes dispara, cómo juzga— está en la skill empaquetada en la imagen, no en esta ficha.
        Editar el prompt cambia la invocación; no reescribe la skill.
      </Paragraph>
      <Paragraph>
        El orden que sigue, con <Text code>mode:agent</Text>, es el de la skill. Primero lee cómo se
        parsean los argumentos y el formato de salida. Resuelve el diff contra <Text code>base:</Text>{' '}
        y pasa un gate de profundidad: <Text code>lite</Text> (ella sola, un revisor de corrección),{' '}
        <Text code>focused</Text> (esa lectura más una adversarial) o <Text code>full</Text> (la
        espina de varios agentes). El gate mira si un cambio mal hecho fallaría en el sitio o en
        silencio (auth, dinero, contrato público, degradación sin error). <Text code>depth:full</Text>{' '}
        no va en nuestra línea, así que el gate decide. En <Text code>full</Text> escribe un resumen
        de intención, elige lentes según el riesgo, las lanza en un lote y cierra con un validador y
        un informe. La prohibición de peer externo deja fuera el revisor cruzado de otro proveedor.
      </Paragraph>
      <Paragraph>
        Lo que tiene que devolver, en cualquier profundidad, es un objeto con <Text code>status</Text>,{' '}
        <Text code>verdict</Text>, <Text code>scope</Text> (base, rama, <Text code>head_sha</Text>,
        ficheros), <Text code>intent</Text>, <Text code>reviewers</Text>, <Text code>findings</Text>,{' '}
        <Text code>actionable_findings</Text> y <Text code>coverage.depth</Text>. Cada hallazgo trae
        título, severidad, fichero, línea, confianza, <Text code>why_it_matters</Text>, evidencias y
        el dueño. <Text code>lite</Text> rellena los huecos de las lentes que no corrió con listas
        vacías. También escribe <Text code>review.json</Text> en el directorio de la corrida; el
        núcleo no lee ese fichero, lee el stdout.
      </Paragraph>
      <OwnedDocument role="cli" />

      <Heading>Qué se hace con el stdout</Heading>
      <Paragraph>
        <Text code>adapt_agent_mode</Text> exige ese JSON. Lo que no pasa el contrato de hallazgo se
        aparta, con el motivo, y no entra en el artefacto. El artefacto válido —aunque la lista esté
        vacía— se guarda por repo, PR, <Text code>head_sha</Text> y modelo. Dos modelos del mismo
        commit no comparten hallazgos.
      </Paragraph>
      <Paragraph>
        En el grafo, <Text code>reviewer</Text> carga el artefacto y pasa cada hallazgo por L0 contra
        el diff que <Text code>scope</Text> obtuvo del VCS, que es independiente del diff que leyó la
        skill. Una cita que no está en ese diff se tira. Lo que queda sigue el mismo merge, la pausa
        y la publicación que el otro grafo. Este grafo no tiene <Text code>verify</Text>, ni política,
        ni <Text code>fix_dispatch</Text>.
      </Paragraph>
    </>
  )
}

function Heading({ children }: { children: string }) {
  return (
    <Title level={5} style={{ marginTop: 20 }}>
      {children}
    </Title>
  )
}
