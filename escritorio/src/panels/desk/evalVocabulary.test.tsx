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
// 088 AF9: el nodo que la perdió va en el detalle, `nodo: hallazgo`.
const NODE_CAUSES = [
  { cause: 'verificador', detail: 'verify: correctness-1' },
  { cause: 'politica', detail: 'policy: security-2' },
  { cause: 'cupo', detail: 'publish: arch-3' },
]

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
      attribution: [
        ...CAUSES.map((cause, index) => ({ id: `a${index}`, cause, detail: 'ajeno' })),
        ...NODE_CAUSES.map((item, index) => ({ id: `n${index}`, ...item })),
      ],
    }),
    cell('auto', { verdict: 'no concluyente' }),
    cell('grafo', { case: 'm-dos' }),
    cell('publicada', { case: 'm-dos', invalid: 'la huella no casa', report: null }),
  ],
  // 088 AF8: el informe por revisor de la medición, como lo suma la API.
  by_role: {
    correctness: {
      labels: 22,
      calls: 21,
      tokens: 304364,
      cases: 7,
      sample: 'ok',
      merged: { findings: 30, tp: 13, tp_any: 13, fp: 12, fp_labeled: 6, recall: 0.5909, precision: 0.52 },
      policy: { findings: 28, tp: 13, tp_any: 13, fp: 10, fp_labeled: 5, recall: 0.5909, precision: 0.5652 },
      published: { findings: 28, tp: 13, tp_any: 13, fp: 10, fp_labeled: 5, recall: 0.5909, precision: 0.5652 },
    },
    security: {
      labels: 2,
      calls: 14,
      tokens: 202706,
      cases: 7,
      sample: 'insuficiente',
      merged: { findings: 3, tp: 1, tp_any: 1, fp: 2, fp_labeled: 2, recall: 0.5, precision: 0.3333 },
    },
    verifier: { labels: 0, calls: 234, tokens: 757920, cases: 7, sample: 'sin etiquetas' },
    orchestrator: { labels: 0, calls: 17, tokens: 107651, cases: 7, sample: 'sin etiquetas' },
  },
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

  it('la ficha nombra resultados, errores graves, motivos, veredictos y configuraciones', async () => {
    shell(
      <EvalCard
        api={{ setTitle: vi.fn() } as never}
        containerApi={{ getPanel: () => undefined, addPanel: vi.fn() } as never}
        params={{ panel: 'eval', runId: RUN.id }}
      />,
    )
    expect(await screen.findByText('Con errores graves')).toBeTruthy()
    expect(screen.getByText('Falsa alarma grave', { selector: '.ant-tag' })).toBeTruthy()
    expect(screen.getByText('No se llamó a su revisor')).toBeTruthy()
    expect(screen.getAllByText('1 de 2 · 50 %')).not.toHaveLength(0)
    // La cabecera y la celda dicen qué se midió (088 AF39).
    expect(screen.getAllByText('Grafo entero').length).toBeGreaterThanOrEqual(2)
    // Los motivos de un nodo (088 AF9).
    expect(screen.getByText('Lo descartó el verificador')).toBeTruthy()
    expect(screen.getByText('Lo descartó la política')).toBeTruthy()
    expect(screen.getByText('No cupo en lo publicado')).toBeTruthy()
    // El informe por revisor (088 AF8), con nombre y sin códigos.
    expect(screen.getByText('Por revisor')).toBeTruthy()
    expect(screen.getByText('Corrección')).toBeTruthy()
    expect(screen.getByText('Pocos datos')).toBeTruthy()
    expect(screen.getByText('Orquestador')).toBeTruthy()
    expect(screen.getAllByText('Sin datos')).toHaveLength(2)
    expect(screen.getByText('59 %')).toBeTruthy()
    expect(screen.getByText(/286 llamadas/)).toBeTruthy()
    expect(visibleCodes()).toEqual([])
  })

  it('una medición anterior, sin informe por revisor, no enseña la tabla', async () => {
    harness.get.mockImplementation((path: string) =>
      path === `/api/eval-runs/${RUN.id}` ? Promise.resolve({ ...RUN, by_role: undefined }) : Promise.reject(new Error(path)),
    )
    shell(
      <EvalCard
        api={{ setTitle: vi.fn() } as never}
        containerApi={{ getPanel: () => undefined, addPanel: vi.fn() } as never}
        params={{ panel: 'eval', runId: RUN.id }}
      />,
    )
    expect(await screen.findByText('Con errores graves')).toBeTruthy()
    expect(screen.queryByText('Por revisor')).toBeNull()
  })
})
