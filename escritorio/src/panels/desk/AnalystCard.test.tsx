import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver

vi.stubGlobal('matchMedia', (query: string) => ({
  matches: false,
  media: query,
  onchange: null,
  addListener: () => undefined,
  removeListener: () => undefined,
  addEventListener: () => undefined,
  removeEventListener: () => undefined,
  dispatchEvent: () => false,
}))

import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'

import { ApiError } from '@/api/client'
import { AnalystCard } from '@/panels/desk/AnalystCard'
import { SESSION_POLL_MS, type AnalystSession } from '@/panels/desk/analyst'
import { rowsFrom } from '@/config/catalog'
import { seedForm } from '@/config/draft'
import { exampleDocument } from '@/config/fixture'
import { analystList, analystSession, judgeResult } from '@/test/analyst'

const harness = vi.hoisted(() => ({
  operador: true,
  get: vi.fn(),
  post: vi.fn(),
  workspace: { mode: 'live' } as Record<string, unknown>,
}))

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client')
  return {
    ...actual,
    api: {
      get: (...args: unknown[]) => harness.get(...args),
      post: (...args: unknown[]) => harness.post(...args),
      del: vi.fn(),
    },
  }
})
vi.mock('@/session/session', () => ({ useSession: () => ({ isOperador: harness.operador }) }))
vi.mock('@/config/workspace', () => ({ useWorkspace: () => harness.workspace }))

const ID = 'an-1a2b3c4d'
const DETAIL = `/api/analyst/sessions/${ID}`

/** El servidor simulado: la sesión y todos sus pasos, servidos desde el cursor. */
let session: AnalystSession
let events: { at: number; kind: string; text: string }[]
let broken: Error | null

function serve(path: string): Promise<unknown> {
  if (broken !== null) return Promise.reject(broken)
  if (path === '/api/analyst/sessions') return Promise.resolve(analystList({ sessions: [session] }))
  if (path === DETAIL) return Promise.resolve(session)
  const match = /\/events\?after=(\d+)$/.exec(path)
  if (path.startsWith(DETAIL) && match !== null) {
    const { state, closed, usage } = session
    return Promise.resolve({ events: events.slice(Number(match[1])), next: events.length, state, closed, usage })
  }
  return Promise.reject(new Error(path))
}

const addPanel = vi.fn()

function show(sessionId?: string) {
  return render(
    <ConfigProvider>
      <App>
        <AnalystCard
          api={{} as never}
          containerApi={{ getPanel: () => undefined, addPanel } as never}
          params={{ panel: 'analyst', ...(sessionId ? { sessionId } : {}) }}
        />
      </App>
    </ConfigProvider>,
  )
}

const polls = () => harness.get.mock.calls.map(([path]) => String(path)).filter((path) => path.includes('/events'))
const advance = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))

// La ficha lo carga aparte: ya cargado, los tests no dependen de lo que tarde.
beforeAll(() => import('@/panels/desk/ReportMarkdown'))

beforeEach(() => {
  harness.operador = true
  harness.workspace = { mode: 'live' }
  broken = null
  session = analystSession()
  events = [{ at: 1798448460, kind: 'estado', text: 'Preparando el clon' }]
  addPanel.mockReset()
  harness.post.mockReset()
  harness.get.mockReset()
  harness.get.mockImplementation(serve)
})

afterEach(() => {
  vi.useRealTimers()
})

describe('lista de sesiones', () => {
  it('dice qué pasó en cada una y la abre', async () => {
    session = analystSession({ state: 'hecha', closed: true, title: 'Verificar menos', pr_url: 'https://github.com/o/r/pull/7' })
    show()
    expect(await screen.findByText('PR abierto')).toBeTruthy()
    expect(screen.getByText('ana')).toBeTruthy()
    expect(screen.getByText('Verificación')).toBeTruthy()
    expect(screen.getByText('12 de 200 llamadas')).toBeTruthy()
    expect(screen.getByText('Verificar menos')).toBeTruthy()
    expect(screen.getByRole('link', { name: `Ver el PR de ${ID}` })).toHaveAttribute('href', 'https://github.com/o/r/pull/7')
    fireEvent.click(screen.getByRole('button', { name: ID }))
    expect(addPanel).toHaveBeenCalledWith(expect.objectContaining({ id: `analyst:${ID}`, component: 'analyst' }))
  })

  it('sin servidor lo dice y deja reintentar', async () => {
    broken = new ApiError(503, { detail: 'La base de datos no responde' })
    show()
    expect(await screen.findByText('La base de datos no responde')).toBeTruthy()
    broken = null
    fireEvent.click(screen.getByRole('button', { name: 'Reintentar' }))
    expect(await screen.findByText('Trabajando')).toBeTruthy()
  })
})

describe('sondeo de una sesión', () => {
  it('sigue con el cursor, aguanta un corte sin perder nada y para al cerrar', async () => {
    vi.useFakeTimers()
    show(ID)
    await advance(0)
    expect(screen.getByText('Preparando el clon')).toBeTruthy()
    expect(polls()).toEqual([`${DETAIL}/events?after=0`])

    events = [...events, { at: 1798448470, kind: 'texto', text: 'Miro el verificador' }]
    session = { ...session, usage: { ...session.usage, calls: 40 } }
    await advance(SESSION_POLL_MS)
    expect(polls().at(-1)).toBe(`${DETAIL}/events?after=1`)
    expect(screen.getByText('Miro el verificador')).toBeTruthy()
    expect(screen.getByText('40 de 200 llamadas')).toBeTruthy()

    broken = new TypeError('Failed to fetch')
    await advance(SESSION_POLL_MS)
    expect(screen.getByText(/Se vuelve a intentar solo/)).toBeTruthy()
    expect(screen.getByText('Miro el verificador')).toBeTruthy()

    broken = null
    events = [...events, { at: 1798448480, kind: 'fin', text: 'Sin mejora' }]
    session = { ...session, state: 'sin mejora', closed: true, summary: 'Nada superó el ruido' }
    await advance(SESSION_POLL_MS)
    expect(polls().at(-1)).toBe(`${DETAIL}/events?after=2`)
    expect(screen.queryByText(/Se vuelve a intentar solo/)).toBeNull()
    expect(screen.getAllByText('Miro el verificador')).toHaveLength(1)
    expect(screen.getByText('Nada superó el ruido')).toBeTruthy()

    const total = harness.get.mock.calls.length
    await advance(SESSION_POLL_MS * 5)
    expect(harness.get.mock.calls.length).toBe(total)
  })

  it('lee una vez más si se cierra antes de que llegue el último paso', async () => {
    vi.useFakeTimers()
    session = analystSession({ state: 'cancelada', closed: true })
    show(ID)
    await advance(SESSION_POLL_MS * 3)
    expect(polls()).toEqual([`${DETAIL}/events?after=0`, `${DETAIL}/events?after=1`])
  })

  it('al desmontar deja de preguntar', async () => {
    vi.useFakeTimers()
    const view = show(ID)
    await advance(SESSION_POLL_MS)
    view.unmount()
    const total = harness.get.mock.calls.length
    await advance(SESSION_POLL_MS * 5)
    expect(harness.get.mock.calls.length).toBe(total)
  })

  it('la salida larga de una orden sale recortada hasta que se pide entera', async () => {
    events = [{ at: 1798448460, kind: 'resultado', text: Array.from({ length: 30 }, (_, i) => `línea ${i}`).join('\n') }]
    show(ID)
    const more = await screen.findByRole('button', { name: 'Ver entero' })
    const log = screen.getByRole('log', { name: 'Pasos de la sesión' })
    expect(log.textContent).not.toContain('línea 29')
    fireEvent.click(more)
    expect(log.textContent).toContain('línea 29')
    expect(screen.getByRole('button', { name: 'Ver menos' })).toHaveAttribute('aria-expanded', 'true')
  })

  it('una sesión que no existe no se reintenta', async () => {
    vi.useFakeTimers()
    broken = new ApiError(404, { detail: 'no' })
    show(ID)
    await advance(SESSION_POLL_MS * 3)
    expect(screen.getByText('Esta sesión no existe.')).toBeTruthy()
    expect(harness.get.mock.calls.filter(([path]) => path === DETAIL)).toHaveLength(1)
  })
})

describe('cancelar', () => {
  it('pide confirmación y lo manda', async () => {
    harness.post.mockResolvedValue(session)
    show(ID)
    fireEvent.click(await screen.findByRole('button', { name: /Cancelar/ }))
    expect(harness.post).not.toHaveBeenCalled()
    fireEvent.click(await screen.findByRole('button', { name: 'Cancelar la sesión' }))
    await waitFor(() => expect(harness.post).toHaveBeenCalledWith(`${DETAIL}/cancel`))
    expect(await screen.findByText(/Cancelando/)).toBeTruthy()
  })

  it('mientras se abre el PR no promete que no lo habrá', async () => {
    session = analystSession({ state: 'publicando' })
    show(ID)
    fireEvent.click(await screen.findByRole('button', { name: /Cancelar/ }))
    expect(await screen.findByText(/Si el PR ya está abierto, se queda abierto/)).toBeTruthy()
    expect(screen.queryByText(/no abre ningún PR/)).toBeNull()
  })

  it('una que esperaba en la cola queda cancelada al momento', async () => {
    session = analystSession({ state: 'en cola', started_at: null })
    harness.post.mockResolvedValue({ ...session, state: 'cancelada', closed: true })
    show(ID)
    fireEvent.click(await screen.findByRole('button', { name: /Cancelar/ }))
    fireEvent.click(await screen.findByRole('button', { name: 'Cancelar la sesión' }))
    expect(await screen.findByText('Sesión cancelada')).toBeTruthy()
  })

  it('un lector ve por qué no puede', async () => {
    harness.operador = false
    show(ID)
    expect(await screen.findByRole('button', { name: /Cancelar/ })).toBeDisabled()
    expect(screen.getByText('Solo el rol operador puede cancelarla.')).toBeTruthy()
  })
})

describe('resultado', () => {
  it('enseña el PR, lo probado, el informe y el aviso de las rutas protegidas', async () => {
    session = analystSession({
      state: 'hecha',
      closed: true,
      title: 'Verificar menos',
      summary: 'Baja las trampas de 12 a 9.',
      pr_url: 'https://github.com/o/r/pull/7',
      protected: ['tests/eval/harness.py'],
      tried: [{ nodo: 'verifier', hipotesis: 'Sobran comentarios', resultado: 'Mejora' }],
      report: '## Antes y después\n\n| a | b |\n|---|---|\n| 12 | 9 |',
    })
    show(ID)
    expect(await screen.findByRole('link', { name: 'Ver el PR' })).toHaveAttribute('href', 'https://github.com/o/r/pull/7')
    expect(screen.getByText('Baja las trampas de 12 a 9.')).toBeTruthy()
    expect(screen.getByText('Sobran comentarios')).toBeTruthy()
    expect(screen.getByText('Esta rama la tiene que revisar una persona')).toBeTruthy()
    expect(screen.getByText('tests/eval/harness.py')).toBeTruthy()
    expect(await screen.findByRole('heading', { name: 'Antes y después' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Cancelar/ })).toBeNull()
  })

  it('dice por qué falló', async () => {
    session = analystSession({ state: 'fallida', closed: true, error: 'la rama no se sube: hay un secreto' })
    show(ID)
    expect(await screen.findByText('la rama no se sube: hay un secreto')).toBeTruthy()
  })

  it('lo que escribe Claude no ejecuta HTML, no carga imágenes y solo enlaza a http(s)', async () => {
    const html = '<img src="https://malo.example/html.png" onerror="alert(1)">'
    events = [{ at: 1798448460, kind: 'texto', text: html }]
    session = analystSession({
      state: 'hecha',
      closed: true,
      title: html,
      summary: html,
      pr_url: 'javascript:alert(1)',
      protected: [html],
      tried: [
        { nodo: '__proto__', hipotesis: html, resultado: html },
        { nodo: 'constructor', hipotesis: '', resultado: '' },
      ],
      report: [
        'Informe final',
        html,
        '<script>alert(1)</script>',
        '<iframe src="https://malo.example"></iframe>',
        '![espía](https://malo.example/pixel.png)',
        '[js](javascript:alert(1)) [datos](data:text/html,x) [correo](mailto:a@b.c) [relativo](/api/session) [sin esquema](//malo.example)',
        '[bueno](https://github.com/o/r)',
      ].join('\n\n'),
    })
    const { container } = show(ID)
    expect(await screen.findByText('Informe final')).toBeTruthy()
    expect(container.querySelectorAll('img, script, iframe')).toHaveLength(0)
    expect(screen.getByText('[imagen: espía]')).toBeTruthy()
    // Ni el PR ni ningún otro enlace: solo el que lleva a una dirección http(s).
    expect([...container.querySelectorAll('a')].map((link) => link.getAttribute('href'))).toEqual([
      'https://github.com/o/r',
    ])
    expect(screen.getByRole('link', { name: 'bueno' })).toHaveAttribute('rel', 'noopener noreferrer')
    expect(screen.getByText(/El enlace al PR no es válido/)).toBeTruthy()
    expect(screen.getByText('constructor')).toBeTruthy()
  })

  it.each(['http://github.com/o/r/pull/7', 'data:text/html,x', '//malo.example', ''])(
    'la lista no enlaza un PR que no sea https: «%s»',
    async (pr_url) => {
      session = analystSession({ state: 'hecha', closed: true, title: 'Con enlace raro', pr_url })
      const { container } = show()
      expect(await screen.findByText('Con enlace raro')).toBeTruthy()
      expect(container.querySelector('a')).toBeNull()
    },
  )
})

describe('el juez', () => {
  const done = (verdict: ReturnType<typeof judgeResult>) =>
    analystSession({
      state: 'hecha',
      closed: true,
      judge_calls: 320,
      pr_url: 'https://github.com/o/r/pull/7',
      verdict,
    })

  it('enseña su tabla en vistos y apartados, y lo que ha gastado', async () => {
    session = done(judgeResult())
    show(ID)
    expect(await screen.findByText('El juez confirma la mejora y hay un PR')).toBeTruthy()
    expect(screen.getByText('320 de 400 llamadas')).toBeTruthy()
    const text = screen.getByRole('region', { name: 'Resultado' }).textContent
    expect(text).toContain('Casos vistos (7)')
    expect(text).toContain('Casos apartados (5)')
    expect(text).toContain('75 %')
    expect(text).toContain('2,3')
    // Sin propuesta de ajustes no hay nada que llevar a Configuración.
    expect(screen.queryByRole('button', { name: /Llevar al borrador/ })).toBeNull()
  })

  it.each([
    ['muestra insuficiente', 'Faltan casos', 'Hay un PR, pero el juez no confirma la mejora'],
    ['empeora', 'Empeora', 'Hay un PR, pero el juez no confirma la mejora'],
    ['no juzgada', 'Sin juzgar', 'Hay un PR, pero el juez no lo ha medido'],
  ])('con «%s» no da la mejora por buena', async (verdict, label, title) => {
    session = done(judgeResult({ verdict, reason: 'porque sí', seen: null, held: null }))
    show(ID)
    expect(await screen.findByText(title)).toBeTruthy()
    expect(screen.getByText(label)).toBeTruthy()
    expect(screen.getByText('Motivo: porque sí.')).toBeTruthy()
    expect(screen.queryByText('Margen de azar')).toBeNull()
  })

  describe('con ajustes propuestos', () => {
    const update = vi.fn()
    const setSection = vi.fn()

    beforeEach(() => {
      update.mockReset()
      setSection.mockReset()
      const rows = rowsFrom(exampleDocument.initial)
      harness.workspace = {
        mode: 'live',
        document: exampleDocument,
        rows,
        values: seedForm(exampleDocument, rows).values,
        update,
        setSection,
        setQuery: vi.fn(),
      }
      session = done(judgeResult({ proposal: { name: 'x', diales: { llm_max_findings: 7 }, guias: {}, modelos: {} } }))
    })

    it('los lleva al borrador, sin publicar', async () => {
      show(ID)
      fireEvent.click(await screen.findByRole('button', { name: /Llevar al borrador/ }))
      expect(update.mock.calls).toEqual([['llm_max_findings', '7']])
      expect(harness.post).not.toHaveBeenCalled()
      expect(screen.getByText('Está en el borrador. Aún no se ha publicado.')).toBeTruthy()
    })

    it('si pisa una guía a medio editar, lo dice y pregunta antes', async () => {
      const values = harness.workspace?.values as Record<string, string>
      const prompts = JSON.parse(values.node_prompts ?? '{}') as Record<string, Record<string, string>>
      prompts.verifier = { ...prompts.verifier, instructions: 'A medio escribir' }
      harness.workspace = { ...harness.workspace, values: { ...values, node_prompts: JSON.stringify(prompts) } }
      session = done(
        judgeResult({
          proposal: { name: 'x', diales: {}, guias: { verifier: { instructions: 'Otra' } }, modelos: {} },
        }),
      )
      show(ID)
      expect(await screen.findByText('Tienes cambios sin publicar en estos ajustes')).toBeTruthy()
      expect(screen.getByText(/se pierde lo que escribiste en: Textos de los nodos \(Verifica/)).toBeTruthy()
      fireEvent.click(screen.getByRole('button', { name: /Llevar al borrador/ }))
      expect(update).not.toHaveBeenCalled()
      fireEvent.click(await screen.findByRole('button', { name: 'Cambiarlo' }))
      expect(update.mock.calls.map(([name]) => name as string)).toEqual(['node_prompts'])
    })

    it('avisa si el juez no los confirma', async () => {
      session = { ...session, verdict: { ...judgeResult(), ...session.verdict, verdict: 'no concluyente' } }
      show(ID)
      expect(await screen.findByText('El juez no confirma que estos ajustes mejoren.')).toBeTruthy()
    })

    it('un lector los ve y no los lleva', async () => {
      harness.operador = false
      show(ID)
      expect(await screen.findByRole('button', { name: /Llevar al borrador/ })).toBeDisabled()
      expect(screen.getByText('Solo el rol operador puede llevarlos.')).toBeTruthy()
    })
  })
})

describe('lo que se aplica solo', () => {
  const applied = {
    level: 'aplica',
    revision: 59,
    changed: ['llm_max_findings'],
    auto_merge: false,
    missing: [] as string[],
  }

  beforeEach(() => {
    session = analystSession({ state: 'hecha', closed: true, pr_url: 'https://github.com/o/r/pull/7', applied })
  })

  const undo = async () => {
    fireEvent.click(await screen.findByRole('button', { name: /Deshacer$/ }))
    expect(harness.post).not.toHaveBeenCalled()
    fireEvent.click(await screen.findByRole('button', { name: 'Volver al valor anterior' }))
  }

  it('con «propone» no dice nada', async () => {
    session = { ...session, applied: null }
    show(ID)
    expect(await screen.findByText(/no se acepta solo/)).toBeTruthy()
    expect(screen.queryByText('Lo que se ha aplicado solo')).toBeNull()
  })

  it('«Deshacer» pregunta, lo manda y enseña cómo queda', async () => {
    harness.post.mockResolvedValue({ ...session, applied: { ...applied, undone: { revision: 60, actor: 'ana' } } })
    show(ID)
    expect(await screen.findByText('Ajustes publicados en la revisión 59')).toBeTruthy()
    await undo()
    expect(await screen.findByText('Ajustes deshechos')).toBeTruthy()
    expect(harness.post).toHaveBeenCalledWith(`${DETAIL}/undo`)
  })

  it('si no se puede deshacer, dice por qué', async () => {
    harness.post.mockRejectedValue(new ApiError(409, 'No se puede deshacer: alguien ha cambiado después: x'))
    show(ID)
    await undo()
    expect(await screen.findByText(/alguien ha cambiado después/)).toBeTruthy()
    expect(screen.getByText('Ajustes publicados en la revisión 59')).toBeTruthy()
  })

  it('un lector lo ve y no lo deshace', async () => {
    harness.operador = false
    show(ID)
    expect(await screen.findByRole('button', { name: /Deshacer$/ })).toBeDisabled()
  })

  it('dice lo que ha faltado', async () => {
    session = { ...session, applied: { ...applied, revision: 0, changed: [], missing: ['main ha cambiado'] } }
    show(ID)
    expect(await screen.findByText('No se ha aplicado nada solo')).toBeTruthy()
    expect(screen.getByText('main ha cambiado')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Deshacer$/ })).toBeNull()
  })

  it('avisa si GitHub lo va a aceptar', async () => {
    session = { ...session, applied: { ...applied, auto_merge: true } }
    show(ID)
    expect(await screen.findByText(/GitHub lo aceptará solo/)).toBeTruthy()
  })

  it('una que salió sola lo dice', async () => {
    session = { ...session, actor: 'programado', request: { ...session.request, origin: 'noche' } }
    show(ID)
    expect(await screen.findByText(/Sola, por la noche/)).toBeTruthy()
  })
})
