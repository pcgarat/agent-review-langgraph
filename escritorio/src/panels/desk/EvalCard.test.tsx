import { beforeEach, describe, expect, it, vi } from 'vitest'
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

import { fireEvent, render, screen, within } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'

import { EvalCard, isUnrecorded, strictVerdict } from '@/panels/desk/EvalCard'

const harness = vi.hoisted(() => ({ get: vi.fn() }))

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client')
  return { ...actual, api: { get: (...args: unknown[]) => harness.get(...args), post: vi.fn(), del: vi.fn() } }
})

function cell(overrides: Record<string, unknown> = {}) {
  return {
    case: 's-reembolso',
    config: 'fabrica',
    review_key: '',
    invalid: '',
    verdict: '',
    path: '',
    report: { metrics: { recall: 1 } },
    gates: [],
    attribution: [],
    ...overrides,
  }
}

describe('corrida', () => {
  beforeEach(() => {
    harness.get.mockReset()
    harness.get.mockImplementation((path: string) => {
      if (path === '/api/eval-runs/ev-11111111')
        return Promise.resolve({
          id: 'ev-11111111',
          conclusion: 'compuertas',
          codigo: 'sha256:abc',
          commit: '',
          created_at: '2026-12-24T01:40:00+00:00',
          cases: ['s-reembolso'],
          mode: 'replay',
          origin: 'escritorio',
          command: 'eval',
          config_document: { recording: 'candidata:gr-0000abcd' },
          cells: [cell({ gates: [{ code: 'p0', detail: 'corte-exclusivo' }] })],
        })
      if (path === '/api/eval-runs')
        return Promise.resolve({
          runs: [
            { id: 'ev-11111111', created_at: null, conclusion: 'compuertas', command: 'eval', mode: 'replay' },
            { id: 'ev-22222222', created_at: null, conclusion: 'base', command: 'eval', mode: 'replay' },
          ],
        })
      if (path === '/api/eval-runs/ev-11111111/compare/ev-22222222')
        return Promise.resolve({
          cells: [
            { case: 's-reembolso', config: 'fabrica', recall: 1, baseline_recall: 0.5, verdict: 'mejora', reason: '' },
          ],
        })
      return Promise.reject(new Error(path))
    })
  })

  it('la prueba de regresión se dice con palabras; sin grabación no cuenta', () => {
    expect(strictVerdict([cell()]).ok).toBe(true)
    expect(strictVerdict([cell({ invalid: 'sin grabación recorded.json', report: null })]).ok).toBe(true)
    expect(isUnrecorded(cell({ invalid: 'sin grabación recorded-auto.json' }))).toBe(true)
    expect(isUnrecorded(cell({ invalid: 'el prompt ya no casa' }))).toBe(false)
    expect(isUnrecorded(cell())).toBe(false)
    const fallo = strictVerdict([cell({ gates: [{ code: 'trampa', detail: 'x' }] })])
    expect(fallo.ok).toBe(false)
    expect(fallo.text).toContain('s-reembolso')
  })

  it('un caso sin grabación sale en gris, no como un fallo, también en una medición vieja', async () => {
    harness.get.mockImplementation((path: string) => {
      if (path === '/api/eval-runs/ev-33333333')
        // Una medición guardada antes de la 085: solo trae el motivo.
        return Promise.resolve({
          id: 'ev-33333333',
          conclusion: 'base',
          codigo: 'sha256:abc',
          commit: '',
          cells: [
            cell(),
            cell({ case: 'l-nomina', invalid: 'sin grabación recorded.json', report: null }),
            cell({ case: 'm-pedido', invalid: 'el prompt ya no casa', report: null }),
          ],
        })
      if (path === '/api/eval-runs') return Promise.resolve({ runs: [] })
      return Promise.reject(new Error(path))
    })
    render(
      <ConfigProvider>
        <App>
          <EvalCard
            api={{ setTitle: vi.fn() } as never}
            containerApi={{ getPanel: () => undefined, addPanel: vi.fn() } as never}
            params={{ panel: 'eval', runId: 'ev-33333333' }}
          />
        </App>
      </ConfigProvider>,
    )
    const nomina = (await screen.findByText('l-nomina')).closest('tr') as HTMLElement
    expect(within(nomina).getAllByText('sin grabación')).toHaveLength(2)
    expect(within(nomina).queryByText('sin nota')).toBeNull()
    expect(within(nomina).queryByText('No se pudo medir')).toBeNull()
    expect(within(nomina).queryByText('invalida')).toBeNull()
    expect(nomina.querySelector('.ant-tag-error')).toBeNull()
    // Una medida rota sigue siendo un fallo.
    const pedido = screen.getByText('m-pedido').closest('tr') as HTMLElement
    expect(within(pedido).getAllByText('No se pudo medir')[0]).toBeTruthy()
    expect(screen.getByText(/Hay errores graves en m-pedido:/)).toBeTruthy()
  })

  it('dos errores de la misma clase salen en una sola etiqueta', async () => {
    harness.get.mockImplementation((path: string) => {
      if (path === '/api/eval-runs/ev-44444444')
        return Promise.resolve({
          id: 'ev-44444444',
          conclusion: 'compuertas',
          codigo: 'sha256:abc',
          commit: '',
          cells: [
            cell({
              gates: [
                { code: 'trampa', detail: 'cayó en 2 trampas' },
                { code: 'trampa', detail: '1 comentario falso marcado como P0 o P1' },
              ],
            }),
          ],
        })
      if (path === '/api/eval-runs') return Promise.resolve({ runs: [] })
      return Promise.reject(new Error(path))
    })
    render(
      <ConfigProvider>
        <App>
          <EvalCard
            api={{ setTitle: vi.fn() } as never}
            containerApi={{ getPanel: () => undefined, addPanel: vi.fn() } as never}
            params={{ panel: 'eval', runId: 'ev-44444444' }}
          />
        </App>
      </ConfigProvider>,
    )
    expect(await screen.findAllByText('Falsa alarma grave')).toHaveLength(1)
  })

  it('enseña los repetidos y por qué no se comparan dos criterios; una medición vieja sale con «—»', async () => {
    const punto = { findings: 5, tp: 1, fp: 0, fp_labeled: 0, recall: 1, precision: 1 }
    const rol = { labels: 1, calls: 1, tokens: 10, cases: 1, sample: 'insuficiente' }
    harness.get.mockImplementation((path: string) => {
      if (path === '/api/eval-runs/ev-55555555')
        return Promise.resolve({
          id: 'ev-55555555',
          conclusion: 'base',
          codigo: 'sha256:abc',
          commit: '',
          cells: [
            cell({ case: 'm-nuevo', report: { metrics: { recall: 1 }, counts: { tp: 1, fn: 0, repeated: 7 } } }),
            cell({
              case: 'm-vivo',
              verdict: 'no concluyente',
              reason: 'se midieron con criterios distintos (versión 2 frente a 1)',
            }),
            cell({ case: 'm-viejo', report: { metrics: { recall: 1 }, counts: { tp: 1, fn: 0 } } }),
          ],
          by_role: {
            correctness: { ...rol, merged: { ...punto, repeated: 4 } },
            security: { ...rol, merged: { ...punto, repeated: null } },
          },
        })
      if (path === '/api/eval-runs')
        return Promise.resolve({
          runs: [{ id: 'ev-22222222', created_at: null, conclusion: 'base', command: 'eval', mode: 'replay' }],
        })
      if (path === '/api/eval-runs/ev-55555555/compare/ev-22222222')
        return Promise.resolve({
          cells: [
            {
              case: 'm-comparado',
              config: 'fabrica',
              recall: 1,
              baseline_recall: 0.5,
              verdict: 'no concluyente',
              reason: 'se midieron con criterios distintos (versión 2 frente a 1)',
            },
          ],
        })
      return Promise.reject(new Error(path))
    })
    render(
      <ConfigProvider>
        <App>
          <EvalCard
            api={{ setTitle: vi.fn() } as never}
            containerApi={{ getPanel: () => undefined, addPanel: vi.fn() } as never}
            params={{ panel: 'eval', runId: 'ev-55555555' }}
          />
        </App>
      </ConfigProvider>,
    )
    expect(await screen.findAllByText('Repetidos')).toHaveLength(2)
    // El valor bajo la columna «Repetidos» de la tabla en la que está la fila.
    const repetidos = (texto: string) => {
      const fila = screen.getByText(texto).closest('tr') as HTMLTableRowElement
      const cabeceras = [...fila.closest('table')!.querySelectorAll('th')].map((th) => th.textContent)
      return fila.cells[cabeceras.indexOf('Repetidos')]?.textContent
    }
    expect(repetidos('m-nuevo')).toBe('7')
    expect(repetidos('m-viejo')).toBe('—')
    const viva = screen.getByText('m-vivo').closest('tr') as HTMLElement
    expect(within(viva).getByText(/se midieron con criterios distintos/)).toBeTruthy()
    expect(repetidos('Corrección')).toBe('4')
    expect(repetidos('Seguridad')).toBe('—')
    fireEvent.mouseDown(screen.getByRole('combobox', { name: 'Medición con la que comparar' }))
    const options = await screen.findAllByText(/Aprobada/)
    const visible = options.find((node) => node.closest('.ant-select-item-option') !== null)
    fireEvent.click(visible ?? options[options.length - 1]!)
    const comparada = (await screen.findByText('m-comparado')).closest('tr') as HTMLElement
    expect(within(comparada).getByText('Sin diferencia clara')).toBeTruthy()
    expect(within(comparada).getByText(/se midieron con criterios distintos/)).toBeTruthy()
  })

  it('dice que se midió con una provisional, enseña el error grave y compara con otra medición', async () => {
    const setTitle = vi.fn()
    render(
      <ConfigProvider>
        <App>
          <EvalCard
            api={{ setTitle } as never}
            containerApi={{ getPanel: () => undefined, addPanel: vi.fn() } as never}
            params={{ panel: 'eval', runId: 'ev-11111111' }}
          />
        </App>
      </ConfigProvider>,
    )
    expect(await screen.findByText('con la provisional gr-0000abcd')).toBeTruthy()
    expect(screen.getByText('Fallo P0 sin encontrar')).toBeTruthy()
    expect(screen.getByText(/la prueba de regresión no pasaría/)).toBeTruthy()
    // La pestaña deja el id y pasa a decir qué es la medición (086 D11).
    expect(setTitle).toHaveBeenCalledWith(expect.stringMatching(/^Con grabación · s-reembolso/))
    const select = screen.getByRole('combobox', { name: 'Medición con la que comparar' })
    fireEvent.mouseDown(select)
    const options = await screen.findAllByText(/Aprobada/)
    const visible = options.find((node) => node.closest('.ant-select-item-option') !== null)
    fireEvent.click(visible ?? options[options.length - 1]!)
    expect(await screen.findByText('Mejora')).toBeTruthy()
    expect(screen.getByText('50 %')).toBeTruthy()
  })
})
