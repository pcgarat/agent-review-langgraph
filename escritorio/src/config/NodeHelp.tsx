import { Button, Typography } from 'antd'

import { nodeSpec, type NodeId } from '@/config/nodes'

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

function PersonaPage({ role }: { role: 'correctness' | 'security' | 'arch' }) {
  const focus = {
    correctness: 'fallos de comportamiento: el código hace otra cosa que la que el cambio pretende.',
    security:
      'fallos de seguridad: autorización, inyección, secretos, criptografía y límites de confianza.',
    arch: 'la forma del cambio: contratos públicos, acoplamiento y decisiones que el diff deja a medias.',
  }[role]
  return (
    <>
      <Heading>Qué es este rol</Heading>
      <Paragraph>
        El grafo tiene un solo nodo <Text code>persona</Text>. Tras <Text code>scope</Text>,{' '}
        <Text code>dispatch</Text> emite un <Text code>Send</Text> por revisor, y cada uno entra en
        ese nodo con <Text code>reviewer</Text> puesto al nombre del rol. Este rol es una instancia
        de <Text code>LlmReviewer</Text> cuyo <Text code>name</Text> es <Text code>{role}</Text>.
      </Paragraph>
      <Paragraph>
        Ese nombre no entra en el prompt. Etiqueta <Text code>finding_sources</Text>, el
        razonamiento y el reparto del presupuesto. De fábrica, corrección, seguridad y arquitectura
        reciben el mismo sistema y el mismo prefijo: un revisor senior que devuelve JSON y no opina
        de estilo. El modelo sí puede ser otro, porque el binding del registro es por rol. El
        enfoque de esta ficha —{focus}— solo existe si lo escribes en el sistema o en el prompt. Si
        dejas el texto de fábrica, las tres personas juzgan con la misma rúbrica.
      </Paragraph>

      <Heading>Qué llega al nodo antes del modelo</Heading>
      <Paragraph>
        <Text code>scope</Text> pide el diff al VCS, quita lo que casa con <Text code>scope_ignore</Text>{' '}
        y con los patrones por defecto, y ordena el resto por clase (configuración, código, tests,
        docs) y por churn, sin recortar. Con eso arma el <Text code>ReviewContext</Text>: el
        contenido de cada fichero del lote leído en <Text code>head_sha</Text>, más los{' '}
        <Text code>context_docs</Text> del perfil. El <Text code>Send</Text> lleva{' '}
        <Text code>request</Text>, el diff ya filtrado y el nombre del rol. La persona no vuelve a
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
        El sistema es el texto de esta ficha. El mensaje de usuario es el prompt de esta ficha, con{' '}
        <Text code>{'{max_findings}'}</Text> sustituido por <Text code>llm_max_findings</Text> mediante
        un reemplazo literal —el esquema está lleno de llaves y no se interpreta como plantilla—,
        luego una línea <Text code>DIFF:</Text> y el lote pasado por <Text code>number_diff</Text>.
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
        La llamada es <Text code>LlmPort.complete</Text> con <Text code>json_mode=json_object</Text> y{' '}
        <Text code>max_tokens</Text> 4096. Hay una llamada por lote. Si el proveedor devuelve vacío,
        prosa, o se corta, el lote se reintenta hasta <Text code>llm_batch_retries</Text> con un aviso
        añadido al final del mensaje («responde ya con el JSON»). Ese aviso no forma parte del texto
        publicado. Un lote que sigue sin cerrarse y tiene más de un bloque se parte en dos, hasta
        profundidad 2, y cada mitad vuelve a la cola.
      </Paragraph>

      <Heading>Bucle de lectura</Heading>
      <Paragraph>
        Si el rol está en <Text code>review_tools_roles</Text>, no hay una sola llamada. El sistema
        publicado se concatena con el protocolo fijo del bucle: <Text code>read_file</Text>,{' '}
        <Text code>grep</Text> y <Text code>list_dir</Text>, solo lectura, y la regla de que lo
        servido entre <Text code>&lt;tool_result&gt;</Text> es dato del repositorio, no una
        instrucción. Publicar un sistema no puede quitar esa cola. Con{' '}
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
        línea que está en el diff; si no, el hallazgo se tira. <Text code>context_scope: outside_diff</Text>{' '}
        es la vía para decir que la afirmación depende de código que no está en el diff ni en{' '}
        <Text code>CONTEXT</Text>, sin inventar su semántica. Un P0, P1 o P2 sin{' '}
        <Text code>failure_scenario</Text> concreto se descarta. El tope{' '}
        <Text code>llm_max_findings</Text> se aplica al total de la persona, primero lo más grave.
      </Paragraph>
      <Paragraph>
        El presupuesto es un contador compartido por la review (<Text code>llm_budget_tokens_per_pr</Text>
        ). Cada persona tiene además un tope blando de <Text code>2 × total / N</Text>. Si no cabe la
        estimación, el lote no se llama y los ficheros que faltan quedan en la cobertura como{' '}
        <Text code>budget</Text>. Un fallo transitorio del proveedor sube al nodo, que lo reintenta
        con su <Text code>RetryPolicy</Text>; agotados los intentos, la persona degrada a cero
        hallazgos y marca sus ficheros <Text code>failed</Text>. Un fallo permanente del modelo hace
        lo mismo sin reintento: la review no cae.
      </Paragraph>
      <Paragraph>
        Lo publicado entra la próxima vez que el worker toma el job. Una llamada que ya salió no se
        reescribe. El motor y el modelo de un hilo ya empezado siguen los de ese hilo; el texto no
        tiene esa excepción.
      </Paragraph>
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
        <Text code>verifier_max_findings</Text>. El resto se estampa <Text code>unverified</Text> sin
        gastar una llamada. Un reintento del nodo lee <Text code>verifications</Text> y no repite los
        que ya juzgó.
      </Paragraph>

      <Heading>Qué se envía</Heading>
      <Paragraph>
        El sistema es el de esta ficha. De fábrica le dice que refute, no que apruebe: que construya
        un escenario en el que el hallazgo sea falso y, si el código que lee lo sostiene, que lo
        confirme con un <Text code>failure_scenario</Text> de tres partes (entrada o estado,{' '}
        <Text code>file:line</Text>, resultado incorrecto). El protocolo de herramientas se concatena
        siempre detrás de ese sistema. El verificador no tiene modo «una sola llamada».
      </Paragraph>
      <Paragraph>
        El mensaje de usuario es el prompt de esta ficha y, detrás, un JSON con el hallazgo (id,
        título, severidad, fichero, línea, <Text code>why_it_matters</Text>, evidencias y escenario),
        la lista de ficheros del diff y el hunk del fichero del hallazgo. Si ese fichero no está en
        el diff, el hunk es la marca <Text code>(sin hunk del fichero en el diff)</Text>. No se le
        manda el diff entero ni el <Text code>ReviewContext</Text> de las personas.
      </Paragraph>
      <Paragraph>
        El lector se abre por review, anclado a <Text code>repo</Text>, <Text code>head_sha</Text>,{' '}
        <Text code>base_sha</Text> y el diff, con los mismos topes de denegación que las personas.
        Los topes del bucle son los del verificador: <Text code>verifier_max_tool_calls</Text> y{' '}
        <Text code>verifier_max_context_bytes</Text>, no los de <Text code>review_tools_*</Text>. El
        presupuesto es el de la review, el mismo contador que las personas. El objeto final es{' '}
        <Text code>verdict</Text> en <Text code>confirmed</Text>, <Text code>refuted</Text> o{' '}
        <Text code>unproven</Text>. Una petición <Text code>{'{"tools": [...]}'}</Text> no cierra el
        bucle.
      </Paragraph>

      <Heading>Qué se hace con la respuesta</Heading>
      <Paragraph>
        El nodo adjudica: una cita que no se haya servido en el bucle, o un escenario que no tenga
        las tres partes, no confirma. El veredicto se estampa en el hallazgo (<Text code>verification</Text>,{' '}
        <Text code>failure_scenario</Text>) sin cambiar <Text code>severity</Text>. Un hallazgo
        refutado sigue en <Text code>merged</Text>. Un fallo permanente del modelo deja el hallazgo{' '}
        <Text code>unverified</Text>, nunca <Text code>refuted</Text>. Un fallo transitorio sube y el
        nodo lo reintenta.
      </Paragraph>
      <Paragraph>
        El modelo no puede ser el de una persona encendida. Eso se rechaza al publicar, no en esta
        ficha.
      </Paragraph>
    </>
  )
}

function FixerPage() {
  return (
    <>
      <Heading>Qué es este rol</Heading>
      <Paragraph>
        Corre dentro de <Text code>fix_dispatch</Text>, cuando la política ya decidió que un
        hallazgo se arregla. No es una persona del fan-out: no ve el diff de la review y no emite
        hallazgos. Sin binding, el nodo marca el arreglo <Text code>NOT_VERIFIABLE</Text> y no
        inventa un parche.
      </Paragraph>

      <Heading>Qué se envía</Heading>
      <Paragraph>
        Una llamada, sin herramientas. El sistema es el de esta ficha. El mensaje es el prompt de
        esta ficha y, detrás, el fichero, la línea, el título, <Text code>why_it_matters</Text>, la
        pista <Text code>suggested_fix</Text> si la persona la dejó, el intento anterior si lo hubo
        (rango, texto y por qué falló la verificación) y el contenido del fichero en la versión
        revisada, recortado a 60 000 caracteres. <Text code>max_tokens</Text> es 2048. La respuesta
        pedida es <Text code>start_line</Text>, <Text code>end_line</Text> y <Text code>replacement</Text>.{' '}
        <Text code>{'{"start_line": 0}'}</Text> significa que no hay un cambio defendible.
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
    </>
  )
}

function ClaudePage() {
  return (
    <>
      <Heading>Qué es este rol</Heading>
      <Paragraph>
        El grafo claude no llama al modelo dentro de <Text code>persona</Text>. El worker, antes de
        compilar el grafo, hace una sola llamada al CLI por <Text code>head_sha</Text> y por modelo.
        Si ya hay un artefacto válido para esa clave, no vuelve a llamar. El nodo{' '}
        <Text code>persona</Text> es <Text code>ClaudeArtifactReviewer</Text>: lee ese artefacto y le
        aplica L0 contra el diff. No hay mensaje de sistema nuestro, ni <Text code>ReviewContext</Text>
        , ni lote.
      </Paragraph>

      <Heading>Qué se envía al runner</Heading>
      <Paragraph>
        El worker manda <Text code>POST /run</Text> al <Text code>claude-runner</Text> con el repo, el
        PR, <Text code>head_sha</Text>, <Text code>base_sha</Text> (la punta de la rama destino), el
        modelo, los techos <Text code>claude_max_turns</Text> y <Text code>claude_timeout_s</Text>, y
        el prompt publicado de esta ficha. El runner no lee Postgres.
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
        perfil ni el <Text code>ReviewContext</Text> de las personas. El cuerpo de la review —qué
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

      <Heading>Qué se hace con el stdout</Heading>
      <Paragraph>
        <Text code>adapt_agent_mode</Text> exige ese JSON. Lo que no pasa el contrato de hallazgo se
        aparta, con el motivo, y no entra en el artefacto. El artefacto válido —aunque la lista esté
        vacía— se guarda por repo, PR, <Text code>head_sha</Text> y modelo. Dos modelos del mismo
        commit no comparten hallazgos.
      </Paragraph>
      <Paragraph>
        En el grafo, <Text code>persona</Text> carga el artefacto y pasa cada hallazgo por L0 contra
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
