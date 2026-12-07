import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'

import { queryKeys } from '@/api/queryKeys'
import type { ReviewDetail } from '@/api/types/review'
import type { PanelState } from '@/api/types/state'
import { AutoRefreshProvider } from '@/components/AutoRefreshContext'
import { ToastProvider } from '@/components/ToastProvider'
import { SessionContext, type SessionContextValue } from '@/session/session'
import { PANEL_STATE } from '@/pages/dashboard/fixture'
import { ReviewPage } from '@/pages/ReviewPage'

import { CLAUDE_QUIET, CLAUDE_REVIEW, DISCARD, REVIEW } from './fixture'

const OPERADOR: SessionContextValue = {
  session: { status: 'authenticated', user: { user: 'ana', role: 'operador' }, error: null },
  isOperador: true,
  refresh: () => {},
  signOut: async () => {},
}

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

/** `EventSource` de mentira: guarda las instancias para poder empujarles eventos. */
class FakeEventSource {
  static instances: FakeEventSource[] = []

  readonly url: string
  readyState = 0
  onopen: (() => void) | null = null
  onerror: (() => void) | null = null
  readonly listeners = new Map<string, ((event: MessageEvent<string>) => void)[]>()

  constructor(url: string) {
    this.url = url
    FakeEventSource.instances.push(this)
  }

  /** El servidor aceptó la conexión: es cuando el hook decide si reinicia. */
  open(): void {
    this.readyState = 1
    this.onopen?.()
  }

  addEventListener(name: string, handler: (event: MessageEvent<string>) => void): void {
    this.listeners.set(name, [...(this.listeners.get(name) ?? []), handler])
  }

  close(): void {
    this.readyState = 2
  }

  emit(name: string, data: unknown): void {
    this.readyState = 1
    const payload = typeof data === 'string' ? data : JSON.stringify(data)
    for (const handler of this.listeners.get(name) ?? []) {
      handler({ data: payload } as MessageEvent<string>)
    }
  }

  /** El navegador se rinde: `CLOSED`, sin evento de cierre del servidor. */
  fail(): void {
    this.readyState = 2
    this.onerror?.()
  }
}

function renderReview(session: SessionContextValue = OPERADOR) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <SessionContext.Provider value={session}>
          <AutoRefreshProvider>
            <ToastProvider>
              <ReviewPage reviewKey={REVIEW.review_key} />
            </ToastProvider>
          </AutoRefreshProvider>
        </SessionContext.Provider>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

/** `GET` de la ficha (y del estado, para el descarte) y `POST` de comandos. */
function stubFetch(detail: ReviewDetail, state: PanelState = PANEL_STATE) {
  const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input)
    if (init?.method === 'POST') {
      return Promise.resolve(jsonResponse({ review_key: detail.review_key, effect: 'decided', actor: 'ana' }))
    }
    if (url === '/api/state') return Promise.resolve(jsonResponse(state))
    return Promise.resolve(jsonResponse(detail))
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

/** El SSE de la ficha, si se abrió: `/api/reviews/<clave>/console`, `/reasoning`… */
function stream(suffix: string): FakeEventSource | undefined {
  return FakeEventSource.instances.find((source) => source.url.endsWith(suffix))
}

describe('ficha de review', () => {
  beforeEach(() => {
    FakeEventSource.instances = []
    vi.stubGlobal('EventSource', FakeEventSource)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('el diagrama marca la pausa y el panel de la derecha se maximiza', async () => {
    stubFetch(REVIEW)
    renderReview()

    expect(await screen.findByRole('heading', { name: 'Pasos' })).toBeInTheDocument()
    expect(screen.getByText('Diff filtrado y contexto preparado')).toBeInTheDocument()
    expect(screen.getByText('Esperando una decisión humana')).toBeInTheDocument()
    expect(document.querySelector('[data-step="hitl"]')).toHaveClass('paused')
    expect(document.querySelector('.step-spinner')).not.toBeInTheDocument()

    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Maximizar' }))
    expect(screen.getByRole('button', { name: 'Restaurar' })).toHaveAttribute('aria-pressed', 'true')
    expect(document.querySelector('.review-side')).toHaveClass('is-max')
    await user.click(screen.getByRole('button', { name: 'Restaurar' }))
    expect(document.querySelector('.review-side')).not.toHaveClass('is-max')
  })

  it('pinta el recorrido con la duración derivada de cada nodo', async () => {
    stubFetch(REVIEW)
    renderReview()

    expect(await screen.findByRole('heading', { name: 'Recorrido' })).toBeInTheDocument()
    // Los sellos son de cierre: el primer nodo no tiene marca de entrada y queda
    // sin duración; `reviewer` cierra 2 s después de `scope` y `merge` 1 min 5 s
    // después de `reviewer`.
    expect(screen.getByTestId('duration-0')).toHaveTextContent('—')
    expect(screen.getByTestId('duration-1')).toHaveTextContent('2 s')
    expect(screen.getByTestId('duration-2')).toHaveTextContent('1 min 5 s')
    expect(screen.getByText('1 min 11 s en total')).toBeInTheDocument()

    // Punto de parada: el siguiente nodo y el tipo de pausa.
    expect(screen.getByText('hitl')).toBeInTheDocument()
    expect(screen.getByText('espera una persona')).toBeInTheDocument()
  })

  it('con el motor claude pinta los pasos traducidos en vez del recorrido', async () => {
    stubFetch(CLAUDE_REVIEW)
    renderReview()

    expect(await screen.findByRole('heading', { name: 'Pasos del CLI' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Recorrido' })).not.toBeInTheDocument()
    expect(screen.getByText('Preparar el diff')).toBeInTheDocument()
    expect(screen.getByText('Leer los hallazgos de Claude')).toBeInTheDocument()
  })

  it('con el motor claude cada paso dice lo que devolvió la skill y lo descartado (034)', async () => {
    const trace = CLAUDE_REVIEW.trace!
    stubFetch({
      ...CLAUDE_REVIEW,
      trace: {
        ...trace,
        nodes: trace.nodes.map((node) =>
          node.name === 'reviewer'
            ? {
                ...node,
                summary: { returned: 1, contract: 0, l0: 1, kept: 0 },
                discarded: [
                  {
                    stage: 'l0' as const,
                    id: '1',
                    title: 'Las horas se calculan en minutos',
                    file: 'frontend/src/pages/dashboard/format.ts',
                    reason: 'la cita no aparece en el diff',
                  },
                ],
              }
            : node,
        ),
      },
    })
    renderReview()

    expect(await screen.findByRole('heading', { name: 'Pasos del CLI' })).toBeInTheDocument()
    expect(screen.getByText('La skill devolvió 1 · 1 descartado por L0')).toBeInTheDocument()
    const toggle = screen.getByText('Ver el descartado')
    expect(toggle.closest('details')).not.toHaveAttribute('open')
    await userEvent.click(toggle)
    expect(screen.getByText('#1 · Las horas se calculan en minutos')).toBeVisible()
    expect(screen.getByText('L0: la cita no aparece en el diff')).toBeVisible()
  })

  it('con el motor llm el recorrido no repite las cifras de los pasos', async () => {
    const trace = REVIEW.trace!
    stubFetch({
      ...REVIEW,
      trace: {
        ...trace,
        nodes: trace.nodes.map((node) =>
          node.name === 'reviewer'
            ? { ...node, summary: { returned: 2, contract: 0, l0: 0, kept: 2 } }
            : node,
        ),
      },
    })
    renderReview()

    expect(await screen.findByRole('heading', { name: 'Recorrido' })).toBeInTheDocument()
    expect(screen.getAllByText('La skill devolvió 2 · 2 entran')).toHaveLength(1)
  })

  it('la ficha dice el motor y el modelo de cada paso (036)', async () => {
    stubFetch({
      ...REVIEW,
      engine: 'llm',
      models: { correctness: 'modelo-a', security: null, verifier: 'modelo-b' },
    })
    renderReview()

    expect(await screen.findByTestId('review-engine')).toHaveTextContent('Motor llm')
    const persona = document.querySelector('[data-step="reviewer"] .step-models')
    expect(persona).toHaveTextContent('correctness: modelo-a · security: sin modelo')
    expect(document.querySelector('[data-step="verify"] .step-models')).toHaveTextContent(
      'verifier: modelo-b',
    )
    expect(document.querySelector('[data-step="scope"] .step-models')).not.toBeInTheDocument()
  })

  it('con el motor claude el título de los pasos lleva el modelo del CLI', async () => {
    stubFetch({ ...CLAUDE_REVIEW, engine: 'claude', models: { cli: 'deepseek-v4-flash' } })
    renderReview()

    expect(
      await screen.findByRole('heading', { name: 'Pasos del CLI · deepseek-v4-flash' }),
    ).toBeInTheDocument()
    expect(screen.getByTestId('review-engine')).toHaveTextContent('Motor claude · deepseek-v4-flash')
  })

  it('avisa cuando la review corre con otro motor o modelo que lo publicado (040 D4)', async () => {
    stubFetch({
      ...REVIEW,
      engine: 'llm',
      models: { correctness: 'modelo-a' },
      pinned_drift: 'Corre con `llm`; lo publicado es `claude`. Relanza para cambiar.',
    })
    renderReview()

    const drift = await screen.findByTestId('review-drift')
    expect(drift).toHaveTextContent('lo publicado es claude')
    expect(drift).not.toHaveTextContent('`')
    expect(within(drift).getByText('claude').tagName).toBe('CODE')
  })

  it('sin deriva de motor no enseña el aviso', async () => {
    stubFetch({ ...REVIEW, engine: 'llm', models: {}, pinned_drift: null })
    renderReview()

    expect(await screen.findByTestId('review-engine')).toBeInTheDocument()
    expect(screen.queryByTestId('review-drift')).not.toBeInTheDocument()
  })

  it('el log es texto plano: las notas y el journal, sin HTML interpretado', async () => {
    stubFetch({
      ...REVIEW,
      notes: ['Fuente estática phpstan: missing.'],
      journal: ['<b>no es negrita</b>'],
    })
    renderReview()

    const log = await screen.findByTestId('review-log')
    expect(log.textContent).toContain('Fuente estática phpstan: missing.')
    // El marcado del journal se pinta tal cual: ni nodos hijos ni negrita.
    expect(log.textContent).toContain('<b>no es negrita</b>')
    expect(log.children).toHaveLength(0)
    expect(within(log).queryByText('no es negrita')).not.toBeInTheDocument()
  })

  it('el formulario de decisión manda `items` con los campos del contrato', async () => {
    const fetchMock = stubFetch(REVIEW)
    renderReview()
    await screen.findByRole('heading', { name: 'Decisión' })

    const user = userEvent.setup()
    // Cada pendiente con su control: el primero se deja en «Publicar» por defecto.
    const second = screen.getByLabelText('Resultado de Nombre poco claro')
    await user.selectOptions(second, 'dropped')
    await user.type(screen.getByLabelText('Nota de Falta un null check'), 'lo arreglo yo')
    await user.click(screen.getByRole('button', { name: 'Decidir' }))

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([, init]) => init?.method === 'POST')
      expect(call).toBeDefined()
      expect(call?.[0]).toBe(
        '/api/reviews/cqm/emotivoo-v2%3A42%3Aabc123%3Apanel/decision',
      )
      expect(JSON.parse(String(call?.[1]?.body))).toEqual({
        items: [
          { finding_id: 'f1', outcome: 'approved', note: 'lo arreglo yo' },
          { finding_id: 'f2', outcome: 'dropped', note: '' },
        ],
      })
    })
  })

  it('al cambiar de review el select no hereda el resultado anterior', async () => {
    const otherKey = 'cqm/otro:9:def456:panel'
    const other: ReviewDetail = {
      ...REVIEW,
      review_key: otherKey,
      trace: { ...REVIEW.trace!, review_key: otherKey, thread_id: otherKey },
      paused: { ...REVIEW.paused!, review_key: otherKey },
    }
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
    // La segunda ficha ya está en caché. Si hubiera que esperarla, el pending
    // desmonta el panel y el select se reiniciaría aunque no hubiera `key`.
    client.setQueryData(queryKeys.review(otherKey), other)
    vi.stubGlobal(
      'fetch',
      vi.fn((input: RequestInfo | URL) => {
        const url = String(input)
        const body = url.includes('otro') ? other : REVIEW
        return Promise.resolve(jsonResponse(body))
      }),
    )

    const page = (reviewKey: string) => (
      <QueryClientProvider client={client}>
        <MemoryRouter>
          <SessionContext.Provider value={OPERADOR}>
            <AutoRefreshProvider>
              <ToastProvider>
                <ReviewPage reviewKey={reviewKey} />
              </ToastProvider>
            </AutoRefreshProvider>
          </SessionContext.Provider>
        </MemoryRouter>
      </QueryClientProvider>
    )

    const { rerender } = render(page(REVIEW.review_key))
    const select = await screen.findByLabelText('Resultado de Falta un null check')
    await userEvent.setup().selectOptions(select, 'dropped')
    expect(select).toHaveValue('dropped')

    rerender(page(otherKey))

    expect(await screen.findByLabelText('Resultado de Falta un null check')).toHaveValue('approved')
    expect(screen.getByText(otherKey)).toBeInTheDocument()
  })

  it('un descarte sin recorrido pinta el log y no rompe la ficha', async () => {
    const state: PanelState = {
      ...PANEL_STATE,
      dead: [
        ...PANEL_STATE.dead,
        {
          review_key: DISCARD.review_key,
          attempts: 2,
          reason: 'proveedor caído',
          discarded_at: '2026-10-24T09:00:00+00:00',
          error: 'HTTP 502',
        },
      ],
    }
    stubFetch(DISCARD, state)
    renderReview()

    expect(await screen.findByRole('heading', { name: 'Descarte' })).toBeInTheDocument()
    expect(screen.getByText(/intentos/)).toHaveTextContent('intentos 2')
    expect(screen.getByTestId('review-log')).toHaveTextContent('worker: intento 2 falló con HTTP 502')
    expect(screen.queryByRole('heading', { name: 'Recorrido' })).not.toBeInTheDocument()
    // Sin traza no hay formulario de decisión ni recorrido que cancelar.
    expect(screen.queryByRole('heading', { name: 'Decisión' })).not.toBeInTheDocument()
  })

  it('no abre ningún SSE cuando el contrato dice que no hay canales', async () => {
    stubFetch(REVIEW)
    renderReview()

    await screen.findByRole('heading', { name: 'Recorrido' })
    expect(screen.queryByRole('heading', { name: 'Consola en vivo' })).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Razonamiento' })).not.toBeInTheDocument()
    expect(FakeEventSource.instances).toHaveLength(0)
  })

  it('abre la consola si `console_available` y pinta sus líneas', async () => {
    stubFetch({ ...REVIEW, console_available: true })
    renderReview()

    await screen.findByRole('heading', { name: 'Consola en vivo' })
    const console_ = stream('/console')
    expect(console_).toBeDefined()
    expect(console_?.url).toBe(
      '/api/reviews/cqm/emotivoo-v2%3A42%3Aabc123%3Apanel/console',
    )

    console_?.emit('line', { seq: 1, stream: 'stdout', text: 'npm test' })
    expect(await screen.findByTestId('review-console')).toHaveTextContent('npm test')

    // El check de seguir el final: sin él la consola no se mueve y el operador
    // solo vería las primeras líneas de una verificación larga.
    expect(screen.getByRole('checkbox', { name: 'Seguir el final' })).toBeChecked()

    // El servidor cierra al terminar la verificación: no es un fallo.
    console_?.emit('end', {})
    expect(await screen.findByText('Transmisión terminada')).toBeInTheDocument()
    expect(console_?.readyState).toBe(2)
  })

  it('una reconexión limpia no duplica las líneas de la consola', async () => {
    // El servidor repite el buffer entero en cada conexión. Si el panel no se
    // reinicia al abrir, las líneas ya pintadas se suman a las del replay. La
    // regla del hook se prueba en `streams.test.tsx`; aquí se comprueba que la
    // ficha la usa de verdad.
    stubFetch({ ...REVIEW, console_available: true })
    renderReview()

    await screen.findByRole('heading', { name: 'Consola en vivo' })
    const primera = stream('/console')
    primera?.open()
    primera?.emit('line', { seq: 1, stream: 'stdout', text: 'npm test' })
    expect(await screen.findByTestId('review-console')).toHaveTextContent('npm test')

    // Una segunda apertura (recarga o vuelta a la ventana que remonta el panel)
    // trae el mismo buffer desde el principio.
    primera?.close()
    await act(async () => {
      window.dispatchEvent(new Event('focus'))
    })

    const segunda = FakeEventSource.instances[FakeEventSource.instances.length - 1]
    if (segunda === undefined) throw new Error('no se abrió el stream tras el focus')
    segunda.open()
    segunda.emit('line', { seq: 0, stream: 'stdout', text: 'npm test' })

    // `npm test` aparece una sola vez, aunque el panel se haya remontado: no se
    // acumula lo viejo con el replay.
    const panel = await screen.findByTestId('review-console')
    await waitFor(() => expect(panel).toHaveTextContent('npm test'))
    expect(panel.textContent?.match(/npm test/g)).toHaveLength(1)
  })

  it('un `404` del SSE se cuenta en pantalla sin romper la ficha', async () => {
    stubFetch({ ...REVIEW, console_available: true })
    renderReview()

    await screen.findByRole('heading', { name: 'Consola en vivo' })
    const console_ = stream('/console')
    // El runner perdió el buffer: el `EventSource` se rinde sin recibir nada.
    console_?.fail()

    expect(
      await screen.findByText('No hay consola disponible para esta review.'),
    ).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Recorrido' })).toBeInTheDocument()
  })

  it('un corte con datos se lee como conexión cerrada, no como error', async () => {
    stubFetch({ ...REVIEW, console_available: true })
    renderReview()

    await screen.findByRole('heading', { name: 'Consola en vivo' })
    const console_ = stream('/console')
    console_?.emit('line', { seq: 1, stream: 'stdout', text: 'npm test' })
    await screen.findByText('npm test')

    console_?.fail()
    expect(await screen.findByText('Se cerró la conexión con la consola.')).toBeInTheDocument()
  })

  it('un stream terminado se cierra sin pintar error', async () => {
    stubFetch({ ...REVIEW, reasoning_available: true })
    renderReview()

    await screen.findByRole('heading', { name: 'Razonamiento' })
    const reasoning = stream('/reasoning')
    expect(reasoning).toBeDefined()
    reasoning?.emit('start', { kind: 'start', role: 'reviewer', batch: 1, total: 2, meta: { files: ['a.py'] } })
    reasoning?.emit('reasoning', { kind: 'reasoning', role: 'reviewer', batch: 1, total: 2, text: 'pienso' })
    expect(await screen.findByText('pienso')).toBeInTheDocument()

    reasoning?.emit('fin', {})
    expect(await screen.findByText('Transmisión terminada')).toBeInTheDocument()
    expect(reasoning?.readyState).toBe(2)
  })

  it('la actividad de Claude solo ofrece lo que existe y no abre un SSE vacío', async () => {
    stubFetch(CLAUDE_QUIET)
    renderReview()

    await screen.findByRole('heading', { name: 'Actividad del CLI' })
    expect(screen.queryByRole('link', { name: 'Descargar la conversación' })).not.toBeInTheDocument()
    expect(stream('/claude/events')).toBeUndefined()
  })

  it('con la actividad disponible sigue el SSE y ofrece la descarga', async () => {
    stubFetch(CLAUDE_REVIEW)
    renderReview()

    await screen.findByRole('heading', { name: 'Actividad del CLI' })
    expect(screen.getByRole('link', { name: 'Descargar la conversación' })).toHaveAttribute(
      'href',
      '/api/reviews/cqm/emotivoo-v2%3A42%3Aabc123%3Apanel/claude/download',
    )
    const events = stream('/claude/events')
    expect(events).toBeDefined()
    // El servidor manda `data:` con la línea entera como JSON *string* (`_sse("line",
    // line)`), o sea doble codificación: aquí se prueba esa forma, no el evento ya
    // desenvuelto.
    const cliLine = JSON.stringify({
      type: 'assistant',
      message: { content: [{ type: 'text', text: 'leyendo el diff' }] },
    })
    events?.emit('line', JSON.stringify(cliLine))
    // Las líneas se aplican en el siguiente frame.
    const panel = await screen.findByTestId('claude-events')
    await waitFor(() => expect(panel).toHaveTextContent('leyendo el diff'))
  })

  it('una línea suelta del CLI se pinta tal cual', async () => {
    stubFetch(CLAUDE_REVIEW)
    renderReview()

    await screen.findByRole('heading', { name: 'Actividad del CLI' })
    const events = stream('/claude/events')
    events?.emit('line', 'texto suelto sin JSON')
    // Las líneas se aplican en el siguiente frame.
    const panel = await screen.findByTestId('claude-events')
    await waitFor(() => expect(panel).toHaveTextContent('texto suelto sin JSON'))
  })

  /** Una línea del CLI tal como la manda el SSE: el evento, como JSON *string*. */
  function cli(event: Record<string, unknown>): string {
    return JSON.stringify(JSON.stringify(event))
  }

  it('cada herramienta es un titular cerrado que gana el recuento con su resultado', async () => {
    stubFetch(CLAUDE_REVIEW)
    renderReview()

    await screen.findByRole('heading', { name: 'Actividad del CLI' })
    const events = stream('/claude/events')
    events?.emit(
      'line',
      cli({ type: 'system', subtype: 'init', cwd: '/repo', uuid: 'i' }),
    )
    events?.emit(
      'line',
      cli({
        type: 'assistant',
        uuid: 'a',
        message: { content: [{ type: 'tool_use', id: 't1', name: 'Read', input: { file_path: '/repo/src/a.py' } }] },
      }),
    )
    events?.emit(
      'line',
      cli({
        type: 'user',
        uuid: 'b',
        message: { content: [{ type: 'tool_result', tool_use_id: 't1', content: '1\timport os\n2\tprint(os)\n' }] },
      }),
    )

    const panel = await screen.findByTestId('claude-events')
    const summary = await within(panel).findByText('src/a.py', { exact: false })
    const details = summary.closest('details')
    expect(details).not.toHaveAttribute('open')
    expect(details).toHaveTextContent('Read src/a.py · 2 líneas')
    // Un solo titular: el resultado no añade fila.
    expect(panel.querySelectorAll('details')).toHaveLength(1)

    await userEvent.click(within(details as HTMLElement).getByText('Read'))
    expect(details).toHaveTextContent('import os')
    expect(details).not.toHaveTextContent('1\timport os')
  })

  it('la prosa no interpreta HTML, no carga imágenes y no deja enlaces javascript:', async () => {
    stubFetch(CLAUDE_REVIEW)
    renderReview()

    await screen.findByRole('heading', { name: 'Actividad del CLI' })
    const text = [
      'Hay <b>negrita</b> y <script>alert(1)</script>.',
      '',
      '![remota](https://example.com/x.png)',
      '',
      '[pulsa](javascript:alert(1)) y **de verdad**',
    ].join('\n')
    stream('/claude/events')?.emit(
      'line',
      cli({ type: 'assistant', uuid: 'p', message: { content: [{ type: 'text', text }] } }),
    )

    const panel = await screen.findByTestId('claude-events')
    await within(panel).findByText('de verdad')
    expect(panel.querySelector('b, script, img')).toBeNull()
    expect(panel.querySelector('strong')).toHaveTextContent('de verdad')
    expect(panel).toHaveTextContent('<b>negrita</b>')
    expect(within(panel).getByText('pulsa').getAttribute('href') ?? '').not.toMatch(/^javascript:/)
  })

  it('al cerrar el stream, lo que sigue en curso dice «sin resultado»', async () => {
    stubFetch(CLAUDE_REVIEW)
    renderReview()

    await screen.findByRole('heading', { name: 'Actividad del CLI' })
    const events = stream('/claude/events')
    events?.emit(
      'line',
      cli({
        type: 'assistant',
        uuid: 'a',
        message: { content: [{ type: 'tool_use', id: 't1', name: 'Bash', input: { command: 'sleep 999' } }] },
      }),
    )
    const panel = await screen.findByTestId('claude-events')
    expect(await within(panel).findByText(/en curso/)).toBeInTheDocument()

    events?.emit('end', {})
    expect(await within(panel).findByText(/sin resultado/)).toBeInTheDocument()
    expect(panel).toHaveTextContent('El CLI no cerró la sesión')
  })

  it('un lector no ve el botón de decidir', async () => {
    stubFetch(REVIEW)
    renderReview({ ...OPERADOR, isOperador: false, session: { status: 'authenticated', user: { user: 'leo', role: 'lector' }, error: null } })

    await screen.findByRole('heading', { name: 'Decisión' })
    expect(screen.queryByRole('button', { name: 'Decidir' })).not.toBeInTheDocument()
    expect(screen.getByText('Solo el rol operador decide.')).toBeInTheDocument()
  })

  it('cierra el `EventSource` al desmontar la ficha', async () => {
    stubFetch({ ...REVIEW, console_available: true, reasoning_available: true })
    const { unmount } = renderReview()

    await screen.findByRole('heading', { name: 'Consola en vivo' })
    const sources = [...FakeEventSource.instances]
    expect(sources.length).toBeGreaterThan(0)
    // `CLOSED` es el único estado que suelta la conexión: un panel que se deja
    // abierto días no puede quedarse con streams de pantallas que ya no existen.
    expect(sources.every((source) => source.readyState !== 2)).toBe(true)

    unmount()
    expect(sources.every((source) => source.readyState === 2)).toBe(true)
  })
})
