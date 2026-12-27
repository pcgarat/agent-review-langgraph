import { beforeEach, describe, expect, it, vi } from 'vitest'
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

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver

import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'

import { ApiError } from '@/api/client'
import { GoldsetCard } from '@/panels/desk/GoldsetCard'

const harness = vi.hoisted(() => ({
  isOperador: true,
  get: vi.fn(),
  post: vi.fn(),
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

vi.mock('@/session/session', () => ({ useSession: () => ({ isOperador: harness.isOperador }) }))
vi.mock('@/config/workspace', () => ({ useWorkspace: () => ({ mode: 'live' }) }))

const LISTA = {
  candidates_available: true,
  cases: [
    {
      name: 's-reembolso',
      title: 'Reembolso',
      pr_id: 1,
      size: 'S',
      labels: { expected: 1, must_not_report: 1, acceptable: 0 },
      recordings: [{ name: 'recorded.json', fingerprint_ok: true, calls: 1 }],
      candidates: [
        {
          id: 'gr-0000abcd',
          case: 's-reembolso',
          recording: 'recorded.json',
          case_fingerprint: 'x',
          created_at: '2026-12-23T10:00:00+00:00',
          model: 'm',
          run_id: '',
          calls: 1,
          promoted_at: null,
        },
      ],
    },
    {
      name: 'm-pedido',
      title: 'Pedido',
      pr_id: 2,
      size: 'M',
      labels: { expected: 2, must_not_report: 0, acceptable: 0 },
      recordings: [{ name: 'recorded.json', fingerprint_ok: false, calls: 1 }],
      candidates: [],
    },
  ],
}

const ESTIMACION = {
  spends: true,
  cases: 2,
  reviewer_calls: 3,
  verifier_calls_max: 0,
  calls: 3,
  at_least: true,
  detail: [],
}

function renderCard(addPanel = vi.fn()) {
  render(
    <ConfigProvider>
      <App>
        <GoldsetCard
          api={{} as never}
          containerApi={{ getPanel: () => undefined, addPanel } as never}
          params={{ panel: 'goldset' }}
        />
      </App>
    </ConfigProvider>,
  )
  return addPanel
}

// Tabla, modal y progreso de antd: con la suite entera en paralelo pasa de 5 s.
describe('panel Gold set', { timeout: 20_000 }, () => {
  beforeEach(() => {
    harness.isOperador = true
    harness.get.mockReset()
    harness.post.mockReset()
    harness.get.mockImplementation((path: string) => {
      if (path === '/api/goldset') return Promise.resolve(LISTA)
      if (path.startsWith('/api/eval/jobs/'))
        return Promise.resolve({
          job_id: 'ej-1',
          state: 'hecho',
          progress: { case: 'm-pedido', index: 1, total: 2, state: 'termina' },
          run_id: 'ev-12345678',
          code: 0,
          error: '',
          log: 'corrida ev-12345678',
          estimate: ESTIMACION,
        })
      return Promise.reject(new Error(path))
    })
  })

  it('enseña las grabaciones con su huella y abre una provisional', async () => {
    const addPanel = renderCard()
    expect(await screen.findByText('s-reembolso')).toBeTruthy()
    expect(screen.getByText('1 fallo · 1 trampa')).toBeTruthy()
    expect(screen.getByText(/caducada/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /gr-0000abcd/ }))
    expect(addPanel).toHaveBeenCalledWith(
      expect.objectContaining({ id: 'candidate:gr-0000abcd', component: 'candidate' }),
    )
  })

  it('grabar de nuevo pide confirmación con la estimación y sigue el trabajo', async () => {
    harness.post
      .mockRejectedValueOnce(new ApiError(409, { detail: 'confirma', estimate: ESTIMACION }))
      .mockResolvedValueOnce({ job_id: 'ej-1', state: 'en cola', estimate: ESTIMACION })
    const addPanel = renderCard()
    await screen.findByText('s-reembolso')
    fireEvent.click(screen.getByText('Grabar de nuevo'))
    fireEvent.click(screen.getByRole('button', { name: 'Medir' }))
    expect(await screen.findByText(/Al menos 3 llamadas al modelo en 2 casos/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Gastar y lanzar' }))
    await waitFor(() => expect(harness.post).toHaveBeenCalledTimes(2))
    expect(harness.post).toHaveBeenLastCalledWith(
      '/api/eval/jobs',
      expect.objectContaining({ mode: 'record', confirm: true, cases: [] }),
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Abrir la medición' }))
    expect(addPanel).toHaveBeenCalledWith(expect.objectContaining({ id: 'eval:ev-12345678' }))
  })

  it('un replay no pregunta', async () => {
    harness.post.mockResolvedValueOnce({ job_id: 'ej-1', state: 'en cola', estimate: { ...ESTIMACION, spends: false } })
    renderCard()
    await screen.findByText('s-reembolso')
    fireEvent.click(screen.getByRole('button', { name: 'Medir' }))
    await waitFor(() => expect(harness.post).toHaveBeenCalledTimes(1))
    expect(harness.post).toHaveBeenCalledWith('/api/eval/jobs', expect.objectContaining({ mode: 'report' }))
    expect(screen.queryByRole('button', { name: 'Gastar y lanzar' })).toBeNull()
  })

  it('«Terminar con error si hay errores graves» solo viaja con «Con grabación» y se desmarca al cambiar de modo', async () => {
    harness.post.mockResolvedValue({ job_id: 'ej-1', state: 'en cola', estimate: ESTIMACION })
    renderCard()
    await screen.findByText('s-reembolso')
    fireEvent.click(screen.getByRole('checkbox', { name: 'Terminar con error si hay errores graves' }))
    fireEvent.click(screen.getByText('Con el modelo real'))
    expect(screen.queryByRole('checkbox', { name: 'Terminar con error si hay errores graves' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Medir' }))
    await waitFor(() => expect(harness.post).toHaveBeenCalledTimes(1))
    expect(harness.post).toHaveBeenLastCalledWith(
      '/api/eval/jobs',
      expect.objectContaining({ mode: 'live', strict: false }),
    )
    // De vuelta a «Con grabación», la casilla sale sin marcar (085 D2).
    fireEvent.click(screen.getByText('Con grabación'))
    expect(
      (screen.getByRole('checkbox', { name: 'Terminar con error si hay errores graves' }) as HTMLInputElement).checked,
    ).toBe(false)
  })

  it('por defecto mide el grafo entero, sin las casillas de un revisor', async () => {
    harness.post.mockResolvedValueOnce({ job_id: 'ej-1', state: 'en cola', estimate: { ...ESTIMACION, spends: false } })
    renderCard()
    await screen.findByText('s-reembolso')
    expect(screen.queryByRole('checkbox', { name: 'Leer otros ficheros' })).toBeNull()
    expect(screen.queryByRole('checkbox', { name: 'Verificador' })).toBeNull()
    // La provisional recorded.json se ofrece: al elegirla impone correctness.
    fireEvent.mouseDown(screen.getByRole('combobox', { name: 'Grabación' }))
    expect((await screen.findAllByText(/Provisional gr-0000abcd/)).length).toBeGreaterThan(0)
    fireEvent.click(screen.getByRole('button', { name: 'Medir' }))
    await waitFor(() => expect(harness.post).toHaveBeenCalledTimes(1))
    expect(harness.post).toHaveBeenCalledWith(
      '/api/eval/jobs',
      expect.objectContaining({ mode: 'report', config: 'grafo', tools: false, verifier: false }),
    )
  })

  it('«Un solo revisor» enseña las casillas y pide correctness', async () => {
    harness.post.mockResolvedValueOnce({ job_id: 'ej-1', state: 'en cola', estimate: { ...ESTIMACION, spends: false } })
    renderCard()
    await screen.findByText('s-reembolso')
    fireEvent.click(screen.getByText('Un solo revisor'))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Verificador' }))
    fireEvent.click(screen.getByRole('button', { name: 'Medir' }))
    await waitFor(() => expect(harness.post).toHaveBeenCalledTimes(1))
    expect(harness.post).toHaveBeenCalledWith(
      '/api/eval/jobs',
      expect.objectContaining({ config: 'correctness', verifier: true }),
    )
  })

  it('«Entero o por grupos» no lleva configuración', async () => {
    harness.post.mockResolvedValueOnce({ job_id: 'ej-1', state: 'en cola', estimate: { ...ESTIMACION, spends: false } })
    renderCard()
    await screen.findByText('s-reembolso')
    fireEvent.click(screen.getByText('Entero o por grupos'))
    expect(screen.queryByText('Qué se mide')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Medir' }))
    await waitFor(() => expect(harness.post).toHaveBeenCalledTimes(1))
    const [, body] = harness.post.mock.calls[0] as [string, Record<string, unknown>]
    expect(body.mode).toBe('banco')
    expect('config' in body).toBe(false)
  })

  it('una provisional elegida en replay no se lleva los casos marcados al grabar de nuevo', async () => {
    harness.post.mockResolvedValueOnce({ job_id: 'ej-1', state: 'en cola', estimate: ESTIMACION })
    renderCard()
    await screen.findByText('s-reembolso')
    // La provisional es una recorded.json: es de un revisor.
    fireEvent.click(screen.getByText('Un solo revisor'))
    fireEvent.mouseDown(screen.getByRole('combobox', { name: 'Grabación' }))
    const options = await screen.findAllByText(/Provisional gr-0000abcd/)
    const option = options.map((item) => item.closest('.ant-select-item-option')).find(Boolean)
    fireEvent.click(option as Element)
    expect(await screen.findByText('Se mide solo el caso de esa grabación.')).toBeTruthy()
    fireEvent.click(screen.getByText('Grabar de nuevo'))
    const row = screen.getByText('m-pedido').closest('tr') as HTMLElement
    fireEvent.click(row.querySelector('input[type="checkbox"]') as Element)
    expect(await screen.findByText('Se mide solo: m-pedido.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Medir' }))
    await waitFor(() => expect(harness.post).toHaveBeenCalledTimes(1))
    expect(harness.post).toHaveBeenCalledWith(
      '/api/eval/jobs',
      expect.objectContaining({ mode: 'record', cases: ['m-pedido'], candidate: '' }),
    )
  })

  it('mide el grafo entero por defecto y las casillas son de «Un solo revisor» (088 AF39)', async () => {
    harness.post.mockResolvedValue({ job_id: 'ej-1', state: 'en cola', estimate: { ...ESTIMACION, spends: false } })
    renderCard()
    await screen.findByText('s-reembolso')
    expect(screen.queryByRole('checkbox', { name: 'Verificador' })).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Medir' }))
    await waitFor(() => expect(harness.post).toHaveBeenCalledTimes(1))
    expect(harness.post).toHaveBeenLastCalledWith(
      '/api/eval/jobs',
      expect.objectContaining({ config: 'grafo', tools: false, verifier: false }),
    )
    fireEvent.click(screen.getByText('Un solo revisor'))
    fireEvent.click(screen.getByRole('checkbox', { name: 'Verificador' }))
    fireEvent.click(screen.getByRole('button', { name: 'Medir' }))
    await waitFor(() => expect(harness.post).toHaveBeenCalledTimes(2))
    expect(harness.post).toHaveBeenLastCalledWith(
      '/api/eval/jobs',
      expect.objectContaining({ config: 'correctness', verifier: true }),
    )
  })

  it('una provisional decide qué se mide', async () => {
    harness.get.mockImplementation((path: string) => {
      if (path !== '/api/goldset') return Promise.reject(new Error(path))
      const [first, ...rest] = LISTA.cases
      if (first === undefined) return Promise.reject(new Error('sin casos'))
      const grafo = { ...first.candidates[0], id: 'gr-0000beef', recording: 'recorded_grafo.json' }
      return Promise.resolve({ ...LISTA, cases: [{ ...first, candidates: [grafo] }, ...rest] })
    })
    renderCard()
    await screen.findByText('s-reembolso')
    fireEvent.click(screen.getByText('Un solo revisor'))
    expect(screen.getByRole('checkbox', { name: 'Verificador' })).toBeTruthy()
    fireEvent.mouseDown(screen.getByRole('combobox', { name: 'Grabación' }))
    const options = await screen.findAllByText(/Provisional gr-0000beef/)
    const option = options.map((item) => item.closest('.ant-select-item-option')).find(Boolean)
    fireEvent.click(option as Element)
    expect(await screen.findByText(/Lo decide la grabación provisional/)).toBeTruthy()
    expect(screen.queryByRole('checkbox', { name: 'Verificador' })).toBeNull()
  })

  it('al medir una provisional no manda la configuración del formulario', async () => {
    harness.post.mockResolvedValue({ job_id: 'ej-1', state: 'en cola', estimate: { ...ESTIMACION, spends: false } })
    renderCard()
    await screen.findByText('s-reembolso')
    fireEvent.mouseDown(screen.getByRole('combobox', { name: 'Grabación' }))
    const options = await screen.findAllByText(/Provisional gr-0000abcd/)
    const option = options.map((item) => item.closest('.ant-select-item-option')).find(Boolean)
    fireEvent.click(option as Element)
    expect(await screen.findByText(/Lo decide la grabación provisional/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Medir' }))
    await waitFor(() => expect(harness.post).toHaveBeenCalledTimes(1))
    const [, body] = harness.post.mock.calls[0] as [string, Record<string, unknown>]
    expect(body.candidate).toBe('gr-0000abcd')
    expect('config' in body).toBe(false)
  })

  it('al medir una provisional de la grabación completa tampoco manda config', async () => {
    harness.get.mockImplementation((path: string) => {
      if (path !== '/api/goldset') return Promise.reject(new Error(path))
      const [first, ...rest] = LISTA.cases
      if (first === undefined) return Promise.reject(new Error('sin casos'))
      const completa = { ...first.candidates[0], id: 'gr-0000cafe', recording: 'recorded_completa.json' }
      return Promise.resolve({ ...LISTA, cases: [{ ...first, candidates: [completa] }, ...rest] })
    })
    harness.post.mockResolvedValue({ job_id: 'ej-1', state: 'en cola', estimate: { ...ESTIMACION, spends: false } })
    renderCard()
    await screen.findByText('s-reembolso')
    fireEvent.mouseDown(screen.getByRole('combobox', { name: 'Grabación' }))
    const options = await screen.findAllByText(/Provisional gr-0000cafe/)
    const option = options.map((item) => item.closest('.ant-select-item-option')).find(Boolean)
    fireEvent.click(option as Element)
    expect(await screen.findByText(/Lo decide la grabación provisional/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Medir' }))
    await waitFor(() => expect(harness.post).toHaveBeenCalledTimes(1))
    const [, body] = harness.post.mock.calls[0] as [string, Record<string, unknown>]
    expect(body.candidate).toBe('gr-0000cafe')
    expect('config' in body).toBe(false)
  })

  it('el lector ve los casos pero no mide', async () => {
    harness.isOperador = false
    renderCard()
    await screen.findByText('s-reembolso')
    expect(screen.queryByRole('button', { name: 'Medir' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Lanzar reviews completas' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Subir la rama' })).toBeNull()
  })
})
