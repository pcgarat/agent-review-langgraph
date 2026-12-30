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

import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'

import { CandidateCard } from '@/panels/desk/CandidateCard'

const harness = vi.hoisted(() => ({ isOperador: true, get: vi.fn(), post: vi.fn() }))

function detalle(overrides: Record<string, unknown> = {}) {
  return {
    candidate: {
      id: 'gr-0000abcd',
      case: 's-reembolso',
      recording: 'recorded.json',
      case_fingerprint: 'x',
      created_at: '2026-12-23T10:00:00+00:00',
      model: 'modelo-x',
      run_id: 'ev-11111111',
      calls: 1,
      promoted_at: null,
    },
    fingerprint_ok: true,
    measurable: true,
    measure_error: '',
    code_matches: true,
    official: null,
    promote: 'make eval-promover CANDIDATA=gr-0000abcd',
    versioned: { name: 'recorded.json', calls: 1 },
    same: false,
    diff: ['--- a', '+++ b', '-texto viejo', '+texto nuevo'],
    diff_truncated: false,
    ...overrides,
  }
}

function montar() {
  render(
    <ConfigProvider>
      <App>
        <CandidateCard
          api={{} as never}
          containerApi={{ getPanel: () => undefined, addPanel: vi.fn() } as never}
          params={{ panel: 'candidate', candidateId: 'gr-0000abcd' }}
        />
      </App>
    </ConfigProvider>,
  )
}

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

describe('candidata', () => {
  beforeEach(() => {
    harness.isOperador = true
    harness.get.mockReset()
    harness.post.mockReset()
    harness.get.mockImplementation((path: string) => {
      if (path.startsWith('/api/eval/candidates/')) return Promise.resolve(detalle())
      return new Promise(() => {})
    })
  })

  it('enseña la diferencia, la orden de hacerla oficial y mide con ella', async () => {
    render(
      <ConfigProvider>
        <App>
          <CandidateCard
            api={{} as never}
            containerApi={{ getPanel: () => undefined, addPanel: vi.fn() } as never}
            params={{ panel: 'candidate', candidateId: 'gr-0000abcd' }}
          />
        </App>
      </ConfigProvider>,
    )
    expect(await screen.findByText('make eval-promover CANDIDATA=gr-0000abcd')).toBeTruthy()
    expect(screen.getByText('+texto nuevo')).toBeTruthy()
    expect(screen.getByText(/modelo-x/)).toBeTruthy()
    harness.post.mockResolvedValueOnce({ job_id: 'ej-2' })
    fireEvent.click(screen.getByRole('button', { name: 'Medir con esta grabación' }))
    await waitFor(() =>
      expect(harness.post).toHaveBeenCalledWith('/api/eval/jobs', { mode: 'report', candidate: 'gr-0000abcd' }),
    )
    expect(await screen.findByText(/ej-2/)).toBeTruthy()
  })

  it('hacer oficial pide confirmación y manda confirm', async () => {
    render(
      <ConfigProvider>
        <App>
          <CandidateCard
            api={{} as never}
            containerApi={{ getPanel: () => undefined, addPanel: vi.fn() } as never}
            params={{ panel: 'candidate', candidateId: 'gr-0000abcd' }}
          />
        </App>
      </ConfigProvider>,
    )
    expect(await screen.findByRole('button', { name: 'Hacerla oficial' })).toBeTruthy()
    harness.post.mockResolvedValueOnce({
      committed: true,
      sha: 'abc1234deadbeef',
      branch: 'trabajo',
      path: 'tests/eval/gold/s-reembolso/recorded.json',
    })
    fireEvent.click(screen.getByRole('button', { name: 'Hacerla oficial' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Hacer oficial' }))
    await waitFor(() =>
      expect(harness.post).toHaveBeenCalledWith('/api/eval/candidates/gr-0000abcd/promote', { confirm: true }),
    )
    expect(await screen.findByText(/commit abc1234/)).toBeTruthy()
  })

  it('si falla la relectura tras hacerla oficial, no dice que falló ni deja repetir', async () => {
    render(
      <ConfigProvider>
        <App>
          <CandidateCard
            api={{} as never}
            containerApi={{ getPanel: () => undefined, addPanel: vi.fn() } as never}
            params={{ panel: 'candidate', candidateId: 'gr-0000abcd' }}
          />
        </App>
      </ConfigProvider>,
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Hacerla oficial' }))
    harness.post.mockResolvedValueOnce({
      committed: true,
      sha: 'abc1234deadbeef',
      branch: 'trabajo',
      path: 'tests/eval/gold/s-reembolso/recorded.json',
    })
    harness.get.mockRejectedValueOnce(new Error('sin red'))
    fireEvent.click(await screen.findByRole('button', { name: 'Hacer oficial' }))
    expect(await screen.findByText('Ya es oficial, pero la ficha no se pudo actualizar')).toBeTruthy()
    expect(screen.getByText(/commit abc1234/)).toBeTruthy()
    expect(screen.queryByText('No se pudo hacer oficial')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Hacerla oficial' })).toBeNull()
    expect(screen.getByText(/oficial desde/)).toBeTruthy()
  })

  it('si la grabación ya estaba igual, no atribuye un commit', async () => {
    render(
      <ConfigProvider>
        <App>
          <CandidateCard
            api={{} as never}
            containerApi={{ getPanel: () => undefined, addPanel: vi.fn() } as never}
            params={{ panel: 'candidate', candidateId: 'gr-0000abcd' }}
          />
        </App>
      </ConfigProvider>,
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Hacerla oficial' }))
    harness.post.mockResolvedValueOnce({
      committed: true,
      created: false,
      sha: 'abc1234deadbeef',
      branch: 'trabajo',
      path: 'tests/eval/gold/s-reembolso/recorded.json',
    })
    fireEvent.click(await screen.findByRole('button', { name: 'Hacer oficial' }))
    expect(await screen.findByText(/no hay commit nuevo/)).toBeTruthy()
    expect(screen.queryByText(/abc1234/)).toBeNull()
  })

  it('si no se sabe si el commit se hizo, no dice que falló', async () => {
    render(
      <ConfigProvider>
        <App>
          <CandidateCard
            api={{} as never}
            containerApi={{ getPanel: () => undefined, addPanel: vi.fn() } as never}
            params={{ panel: 'candidate', candidateId: 'gr-0000abcd' }}
          />
        </App>
      </ConfigProvider>,
    )
    fireEvent.click(await screen.findByRole('button', { name: 'Hacerla oficial' }))
    harness.post.mockResolvedValueOnce({
      committed: false,
      commit_unknown: true,
      commit_error: 'stack-status no llegó a contestar',
      sha: '',
      branch: 'trabajo',
      path: 'tests/eval/gold/s-reembolso/recorded.json',
    })
    fireEvent.click(await screen.findByRole('button', { name: 'Hacer oficial' }))
    expect(await screen.findByText(/no se sabe si el commit se hizo/)).toBeTruthy()
    expect(screen.queryByText(/el commit no se hizo/)).toBeNull()
  })

  it('el lector no ve el botón de hacerla oficial', async () => {
    harness.isOperador = false
    render(
      <ConfigProvider>
        <App>
          <CandidateCard
            api={{} as never}
            containerApi={{ getPanel: () => undefined, addPanel: vi.fn() } as never}
            params={{ panel: 'candidate', candidateId: 'gr-0000abcd' }}
          />
        </App>
      </ConfigProvider>,
    )
    expect(await screen.findByText('make eval-promover CANDIDATA=gr-0000abcd')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Hacerla oficial' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Medir con esta grabación' })).toBeNull()
  })

  it('si no se puede medir, lo dice con el motivo y desactiva los botones', async () => {
    harness.get.mockImplementation(() =>
      Promise.resolve(
        detalle({
          measurable: false,
          measure_error: 'el prompt del rol correctness no casa la grabacion',
        }),
      ),
    )
    montar()
    expect(await screen.findByText('no se puede medir')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Hacerla oficial' })).toHaveProperty('disabled', true)
    expect(screen.getByRole('button', { name: 'Medir con esta grabación' })).toHaveProperty(
      'disabled',
      true,
    )
  })

  it('si no se puede medir y web lleva otro código, avisa en la ficha antes de regrabar', async () => {
    harness.get.mockImplementation(() =>
      Promise.resolve(detalle({ measurable: false, measure_error: 'no casa', code_matches: false })),
    )
    montar()
    expect(await screen.findByText(/lleva otro código que la rama/)).toBeTruthy()
    expect(screen.getByText(/make up/)).toBeTruthy()
  })

  it.each([
    ['no se puede medir con el código de la rama', { measurable: false, code_matches: true }],
    ['no se puede medir y no se sabe qué código lleva web', { measurable: false, code_matches: null }],
    ['se puede medir aunque web lleve otro código', { measurable: true, code_matches: false }],
  ])('la ficha no aconseja make up si %s', async (_caso, campos) => {
    harness.get.mockImplementation(() => Promise.resolve(detalle(campos)))
    montar()
    await screen.findByRole('button', { name: 'Hacerla oficial' })
    expect(screen.queryByText(/lleva otro código que la rama/)).toBeNull()
  })

  it('dice «fue oficial» si se promovió pero la oficial de hoy es otra', async () => {
    harness.get.mockImplementation(() =>
      Promise.resolve(
        detalle({
          candidate: {
            id: 'gr-0000abcd',
            case: 's-reembolso',
            recording: 'recorded.json',
            case_fingerprint: 'x',
            created_at: '2026-12-23T10:00:00+00:00',
            model: 'modelo-x',
            run_id: 'ev-11111111',
            calls: 1,
            promoted_at: '2026-12-23T11:00:00+00:00',
          },
          official: { id: 'gr-9999ffff', created_at: '2026-12-22T09:00:00+00:00' },
        }),
      ),
    )
    montar()
    expect(await screen.findByText('fue oficial')).toBeTruthy()
    expect(screen.queryByText(/oficial desde/)).toBeNull()
  })

  it('el diálogo avisa si es más antigua que la oficial y si web lleva otro código', async () => {
    harness.get.mockImplementation(() =>
      Promise.resolve(
        detalle({
          candidate: {
            id: 'gr-0000abcd',
            case: 's-reembolso',
            recording: 'recorded.json',
            case_fingerprint: 'x',
            created_at: '2026-12-22T10:00:00+00:00',
            model: 'modelo-x',
            run_id: 'ev-11111111',
            calls: 1,
            promoted_at: null,
          },
          official: { id: 'gr-9999ffff', created_at: '2026-12-23T10:00:00+00:00' },
          code_matches: false,
        }),
      ),
    )
    montar()
    fireEvent.click(await screen.findByRole('button', { name: 'Hacerla oficial' }))
    expect(await screen.findByText(/más antigua que la oficial/)).toBeTruthy()
    expect(screen.getByText(/make up/)).toBeTruthy()
  })
})
