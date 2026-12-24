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

import { render, screen } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'

import { RAW_CODES } from '@/help/evalTerms'
import { EvalCard } from '@/panels/desk/EvalCard'
import { EvalNav } from '@/panels/desk/EvalNav'

/**
 * Ninguna pantalla de Evaluaciones enseña un código en lugar de su nombre
 * (086 EC10). Los datos llevan cada código que guarda la API; el texto visible
 * no puede contener ninguno como palabra suelta.
 */

const harness = vi.hoisted(() => ({ get: vi.fn() }))

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client')
  return { ...actual, api: { get: (...args: unknown[]) => harness.get(...args), post: vi.fn(), del: vi.fn() } }
})

vi.mock('@/config/workspace', () => ({ useWorkspace: () => ({ mode: 'live' }) }))

const CAUSES = ['trampa', 'invisible', 'lote', 'puerta', 'roster', 'ancla', 'revisor']

function cell(config: string, overrides: Record<string, unknown> = {}) {
  return {
    case: 's-uno',
    config,
    review_key: '',
    invalid: '',
    verdict: '',
    path: '',
    report: { metrics: { recall: 0.5 }, counts: { tp: 1, fn: 1 } },
    gates: [],
    attribution: [],
    ...overrides,
  }
}

const RUN = {
  id: 'ev-00000001',
  conclusion: 'compuertas',
  codigo: 'sha256:abc',
  commit: '',
  created_at: '2026-12-24T01:40:00+00:00',
  cases: ['s-uno', 'm-dos'],
  mode: 'replay',
  origin: 'cli',
  command: 'banco',
  config_document: { name: 'grafo' },
  cells: [
    cell('fabrica', {
      verdict: 'base',
      gates: [
        { code: 'p0', detail: 'x' },
        { code: 'trampa', detail: 'x' },
        { code: 'lote', detail: 'x' },
      ],
      attribution: CAUSES.map((cause, index) => ({ id: `a${index}`, cause, detail: 'ajeno' })),
    }),
    cell('auto', { verdict: 'no concluyente' }),
    cell('grafo', { case: 'm-dos' }),
    cell('publicada', { case: 'm-dos', invalid: 'la huella no casa', report: null }),
  ],
}

const RUNS = ['base', 'compuertas', 'invalida', 'muestra', 'no concluyente', 'mejora', ''].map((conclusion, index) => ({
  id: `ev-0000000${index}`,
  created_at: '2026-12-24T01:40:00+00:00',
  conclusion,
  command: index % 2 ? 'eval' : 'launch',
  mode: index % 2 ? 'live' : 'muestra',
  commit: '',
  config: ['fabrica', 'auto', 'publicada', 'grafo'][index % 4],
  cases: ['s-uno'],
})).concat({
  id: 'ev-00000099',
  created_at: '2026-12-24T01:40:00+00:00',
  conclusion: 'no concluyente',
  command: 'banco',
  mode: 'replay',
  commit: '',
  config: 'banco',
  cases: ['s-uno'],
})

function visibleCodes(): string[] {
  const text = document.body.textContent ?? ''
  return RAW_CODES.filter((code) => new RegExp(`(^|[^\\p{L}-])${code}([^\\p{L}-]|$)`, 'u').test(text))
}

function shell(children: React.ReactNode) {
  return render(
    <ConfigProvider>
      <App>{children}</App>
    </ConfigProvider>,
  )
}

describe('vocabulario de Evaluaciones', () => {
  beforeEach(() => {
    harness.get.mockReset()
    harness.get.mockImplementation((path: string) => {
      if (path === '/api/eval-runs') return Promise.resolve({ runs: RUNS })
      if (path === `/api/eval-runs/${RUN.id}`) return Promise.resolve(RUN)
      return Promise.reject(new Error(path))
    })
  })

  it('la lista nombra cada resultado, modo y configuración', async () => {
    shell(
      <EvalNav
        api={{} as never}
        containerApi={{ getPanel: () => undefined, addPanel: vi.fn() } as never}
        params={{ panel: 'evaluaciones' }}
      />,
    )
    expect(await screen.findAllByText(/Reviews completas/)).not.toHaveLength(0)
    expect(visibleCodes()).toEqual([])
  })

  it('la ficha nombra resultados, controles, motivos, veredictos y configuraciones', async () => {
    shell(
      <EvalCard
        api={{ setTitle: vi.fn() } as never}
        containerApi={{ getPanel: () => undefined, addPanel: vi.fn() } as never}
        params={{ panel: 'eval', runId: RUN.id }}
      />,
    )
    expect(await screen.findByText('Controles fallidos')).toBeTruthy()
    expect(screen.getByText('Señuelo publicado', { selector: '.ant-tag' })).toBeTruthy()
    expect(screen.getByText('No lo eligió el orquestador')).toBeTruthy()
    expect(screen.getAllByText('1 de 2 · 50 %')).not.toHaveLength(0)
    // La cabecera y la celda dicen qué se midió (088 AF39).
    expect(screen.getAllByText('Grafo de producción').length).toBeGreaterThanOrEqual(2)
    expect(visibleCodes()).toEqual([])
  })
})
