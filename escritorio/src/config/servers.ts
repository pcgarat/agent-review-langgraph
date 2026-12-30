/**
 * Qué hace cada contenedor del Compose, y cómo se lee su estado.
 *
 * El texto vive aquí, no en el API: si Docker no responde, la sección sigue
 * explicando cada servicio. El estado (`running`, `healthy`, …) sí llega de
 * `GET /api/stack`.
 */

export interface ServerSpec {
  name: string
  title: string
  help: string
  /** Termina a propósito. Salir con 0 es el estado bueno, no una caída. */
  completes?: boolean
}

export const SERVERS: readonly ServerSpec[] = [
  {
    name: 'api',
    title: 'API',
    help: 'Recibe la salida del CI, comprueba la firma y deja el artefacto para que empiece la revisión.',
  },
  {
    name: 'worker',
    title: 'Worker',
    help: 'Ejecuta la revisión: lee la cola, llama a los modelos y publica el resultado. Es el único que escribe en el repositorio.',
  },
  {
    name: 'fix-worker',
    title: 'Worker de arreglos',
    help: 'Pide al sandbox que compruebe un parche. No publica nada y no tiene las credenciales del repositorio.',
  },
  {
    name: 'eval-worker',
    title: 'Worker de evaluación',
    help: 'Hace las mediciones de Evaluaciones que se piden desde el escritorio, de una en una y en su propia cola. Una grabación nueva queda como provisional: no escribe en el repositorio.',
  },
  {
    name: 'sandbox-runner',
    title: 'Sandbox',
    help: 'Clona el cambio y corre la verificación en un contenedor efímero, con un Docker distinto del de este stack.',
  },
  {
    name: 'claude-runner',
    title: 'Runner de Claude',
    help: 'Ejecuta la skill de Claude cuando el motor de la revisión es Claude. Guarda la sesión y el checkout.',
  },
  {
    name: 'nan-gateway-token',
    title: 'Clave del gateway',
    completes: true,
    help: 'Escribe una vez la clave interna del gateway y termina. Parado, con salida correcta, es lo esperado.',
  },
  {
    name: 'nan-gateway',
    title: 'Gateway del clúster',
    help: 'Traduce las llamadas de Claude al clúster. La clave del clúster no sale de este contenedor.',
  },
  {
    name: 'nan-gateway-egress',
    title: 'Salida del gateway',
    help: 'Cierra la red del gateway: solo el DNS que necesita y el puerto 443 del clúster.',
  },
  {
    name: 'analista-gateway-token',
    title: 'Clave de la pasarela del analista',
    completes: true,
    help: 'Escribe una vez la clave interna de la pasarela del analista y termina. Parado, con salida correcta, es lo esperado.',
  },
  {
    name: 'analista-gateway',
    title: 'Pasarela del analista',
    help: 'Lleva al modelo las llamadas del analista, las cuenta y corta al llegar al tope. La clave del modelo no sale de este contenedor.',
  },
  {
    name: 'analista',
    title: 'Analista',
    help: 'Claude busca una mejora en su propia copia del repositorio, la mide y propone el cambio. Reiniciarlo corta la sesión en curso, que queda como fallida.',
  },
  {
    name: 'analista-egress',
    title: 'Red del analista',
    help: 'Impide que Claude llegue a los datos, al resto de los contenedores y a esta máquina. Le deja Internet y su pasarela.',
  },
  {
    name: 'juez',
    title: 'Juez del analista',
    help: 'Mide el cambio que propone Claude con casos que Claude no ha visto. Reiniciarlo deja sin juzgar la rama que esté midiendo: su PR se abre igual.',
  },
  {
    name: 'juez-egress',
    title: 'Red del juez',
    help: 'Deja al código que se mide sin más red que la pasarela del analista.',
  },
  {
    name: 'teams-bot',
    title: 'Bot de Teams',
    help: 'Publica las pausas en el canal y trae la respuesta de vuelta a la cola.',
  },
  {
    name: 'web',
    title: 'Panel',
    help: 'Sirve el panel y el API del escritorio. Lee el estado y publica la configuración; no ejecuta la revisión.',
  },
  {
    name: 'escritorio',
    title: 'Escritorio',
    help: 'La pantalla desde la que se configura y se arranca el resto. Habla con el panel; no ejecuta la revisión.',
  },
  {
    name: 'postgres',
    title: 'Postgres',
    help: 'Guarda el recorrido de cada revisión y la configuración publicada.',
  },
  {
    name: 'redis',
    title: 'Redis',
    help: 'Guarda las colas, las pausas, los descartes y el histórico. No es una caché: si se borra, se pierde ese estado.',
  },
  {
    name: 'stack-status',
    title: 'Lectura de Docker',
    help:
      'Mira el estado de cada contenedor, reinicia los de la lista, deja leer su log y arranca el resto del stack cuando el operador lo pide. No toca el panel ni los datos.',
  },
]

/** Los que vuelven solos. El panel, los datos y el gateway no están (ADR-0052). */
export const RESTARTABLE: ReadonlySet<string> = new Set([
  'api',
  'worker',
  'fix-worker',
  'eval-worker',
  'sandbox-runner',
  'claude-runner',
  'analista',
  'teams-bot',
])

/** Mismo conjunto que reiniciar, otro nombre: leer el log no es reiniciar (ADR-0060). */
export const LOGGABLE: ReadonlySet<string> = RESTARTABLE

const UNKNOWN_HELP = 'Esta versión no describe este contenedor. Sigue en la lista porque Docker lo tiene en el proyecto.'

export interface StackService {
  name: string
  state: string
  health: string
  exit_code: number | null
}

export interface StackReport {
  available: boolean
  services: StackService[]
}

export type ServerTone = 'ok' | 'warn' | 'bad' | 'muted'

export interface ServerRow {
  name: string
  title: string
  help: string
  status: string
  tone: ServerTone
}

export const EXAMPLE_REPORT: StackReport = {
  available: true,
  services: SERVERS.map((spec) =>
    spec.completes
      ? { name: spec.name, state: 'exited', health: '', exit_code: 0 }
      : { name: spec.name, state: 'running', health: 'healthy', exit_code: null },
  ),
}

export function serverRows(report: StackReport | null): ServerRow[] {
  if (report === null || !report.available) {
    return SERVERS.map((spec) => rowOf(spec, 'Sin lectura', 'muted'))
  }
  const live = new Map(report.services.map((item) => [item.name, item]))
  const known = new Set(SERVERS.map((spec) => spec.name))
  const listed = SERVERS.map((spec) => describe(spec, live.get(spec.name)))
  const extra = report.services
    .filter((item) => !known.has(item.name))
    .map((item) => describe({ name: item.name, title: item.name, help: UNKNOWN_HELP }, item))
  return [...listed, ...extra]
}

function describe(spec: ServerSpec, live: StackService | undefined): ServerRow {
  if (live === undefined) return rowOf(spec, 'No creado', 'warn')
  const { state, health, exit_code: exitCode } = live
  if (state === 'running' && health === 'healthy') return rowOf(spec, 'En marcha', 'ok')
  if (state === 'running' && health === 'starting') return rowOf(spec, 'Arrancando', 'warn')
  if (state === 'running' && health === 'unhealthy') return rowOf(spec, 'No responde', 'bad')
  if (state === 'running') return rowOf(spec, 'En marcha', 'ok')
  if (state === 'restarting') return rowOf(spec, 'Reiniciando', 'warn')
  if (state === 'paused') return rowOf(spec, 'En pausa', 'warn')
  if (state === 'created') return rowOf(spec, 'Creado', 'warn')
  if (state === 'dead') return rowOf(spec, 'Caído', 'bad')
  if (state === 'exited' && spec.completes === true && exitCode === 0) return rowOf(spec, 'Hecho', 'ok')
  if (state === 'exited' && spec.completes === true && exitCode !== null && exitCode !== 0) {
    return rowOf(spec, 'Terminó mal', 'bad')
  }
  if (state === 'exited') return rowOf(spec, 'Parado', 'bad')
  return rowOf(spec, 'Desconocido', 'warn')
}

function rowOf(spec: ServerSpec, status: string, tone: ServerTone): ServerRow {
  return { name: spec.name, title: spec.title, help: spec.help, status, tone }
}
