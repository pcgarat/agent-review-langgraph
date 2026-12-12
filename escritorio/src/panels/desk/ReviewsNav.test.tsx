class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver

import { act, fireEvent, render, screen, within } from '@testing-library/react'
import { ConfigProvider } from 'antd'
import type { DockviewApi, IDockviewPanelProps } from 'dockview-react'
import { beforeEach, vi } from 'vitest'

import { api, ApiError } from '@/api/client'

import { ReviewsNav } from './ReviewsNav'
import { REVIEWS_REFRESH } from './reviews'

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client')
  return {
    ...actual,
    api: { get: vi.fn(), post: vi.fn(), del: vi.fn() },
  }
})

const STATE = {
  queue: [{ review_key: 'org/repo:1', engine: 'llm' }],
  active: [{ review_key: 'org/repo:2', engine: 'claude', models: { cli: 'glm' } }],
  paused: {
    human: [{ review_key: 'org/repo:3', engine: 'llm' }],
    fix: [{ review_key: 'org/repo:4', engine: 'llm' }],
  },
  parked: [{ review_key: 'org/repo:5', engine: 'claude' }],
  dead: [
    { review_key: 'org/repo:9', engine: 'llm' },
    { review_key: 'org/repo:10', engine: 'llm' },
  ],
}

const HISTORY = [
  { review_key: 'org/repo:7', engine: 'llm' },
  { review_key: 'org/repo:8', engine: 'claude', models: { cli: 'opus' } },
]

function mockLists(state: unknown = STATE, history: unknown = HISTORY) {
  vi.mocked(api.get).mockImplementation((path: string) => {
    if (path === '/api/state') return Promise.resolve(state)
    if (path.startsWith('/api/history')) return Promise.resolve(history)
    return Promise.reject(new Error(path))
  })
}

function dock(existing?: { updateParameters: ReturnType<typeof vi.fn>; setActive: ReturnType<typeof vi.fn> }) {
  const addPanel = vi.fn()
  const panel = existing === undefined ? undefined : { id: 'review', api: existing }
  const apiDock = {
    addPanel,
    getPanel: (id: string) => (id === 'review' ? panel : undefined),
  }
  return { api: apiDock as unknown as DockviewApi, addPanel }
}

function renderNav(containerApi: DockviewApi = dock().api) {
  return render(
    <ConfigProvider>
      <ReviewsNav
        {...({
          containerApi,
          params: { panel: 'reviews' },
          api: { isVisible: true },
        } as unknown as IDockviewPanelProps)}
      />
    </ConfigProvider>,
  )
}

function viewControl() {
  const box = screen.getByRole('combobox', { name: 'Filtros de reviews' }).closest('.ant-select')
  if (box === null) throw new Error('falta el desplegable de vistas')
  return box
}

function openViews() {
  fireEvent.mouseDown(screen.getByRole('combobox', { name: 'Filtros de reviews' }))
}

async function chooseView(name: string) {
  openViews()
  fireEvent.click(await screen.findByTitle(name))
}

beforeEach(() => {
  vi.mocked(api.get).mockReset()
})

describe('pestaña Reviews', () => {
  it('abre en curso y, debajo, las últimas terminadas', async () => {
    mockLists()
    renderNav()
    const ongoing = await screen.findByRole('region', { name: 'En curso' })
    const finished = screen.getByRole('region', { name: 'Últimas terminadas' })
    expect(within(ongoing).getByRole('button', { name: /org\/repo:1/ })).toHaveTextContent('En cola')
    expect(within(ongoing).getByRole('button', { name: /org\/repo:1/ })).toHaveTextContent('llm')
    expect(within(ongoing).getByRole('button', { name: /org\/repo:2/ })).toHaveTextContent('En marcha')
    expect(within(ongoing).getByRole('button', { name: /org\/repo:2/ })).toHaveTextContent('claude · glm')
    expect(within(ongoing).getByRole('button', { name: /org\/repo:3/ })).toHaveTextContent('Pausa humana')
    expect(within(ongoing).getByRole('button', { name: /org\/repo:4/ })).toHaveTextContent('Pausa de fix')
    expect(within(ongoing).getByRole('button', { name: /org\/repo:5/ })).toHaveTextContent('Aparcada')
    expect(within(ongoing).queryByRole('button', { name: /org\/repo:9/ })).toBeNull()
    expect(within(finished).getByRole('button', { name: /org\/repo:7/ })).toHaveTextContent('Terminada')
    expect(within(finished).getByRole('button', { name: /org\/repo:8/ })).toHaveTextContent('claude · opus')
    expect(within(ongoing).queryByRole('button', { name: /org\/repo:7/ })).toBeNull()
    expect(api.get).toHaveBeenCalledWith('/api/state')
    expect(api.get).toHaveBeenCalledWith('/api/history?limit=500')
    expect(viewControl()).toHaveTextContent('En curso y últimas')
  })

  it('un filtro deja solo ese estado', async () => {
    mockLists()
    renderNav()
    await screen.findByRole('region', { name: 'En curso' })
    await chooseView('En cola')
    const only = await screen.findByRole('region', { name: 'En cola' })
    expect(within(only).getByRole('button', { name: /org\/repo:1/ })).toBeTruthy()
    expect(within(only).queryByRole('button', { name: /org\/repo:2/ })).toBeNull()
    expect(within(only).queryByRole('button', { name: /org\/repo:7/ })).toBeNull()
    expect(screen.queryByRole('region', { name: 'Últimas terminadas' })).toBeNull()
    expect(viewControl()).toHaveTextContent('En cola')
  })

  it('el filtro de descartes enseña el número aunque esté elegida otra vista', async () => {
    mockLists()
    renderNav()
    await screen.findByRole('region', { name: 'En curso' })
    openViews()
    expect(await screen.findByTitle('Descartes 2')).toBeInTheDocument()
    fireEvent.click(screen.getByTitle('En marcha'))
    openViews()
    expect(await screen.findByTitle('Descartes 2')).toBeInTheDocument()
  })

  it('elegir una fila actualiza la ficha principal si ya está abierta', async () => {
    mockLists()
    const updateParameters = vi.fn()
    const setActive = vi.fn()
    const { addPanel, api: containerApi } = dock({ updateParameters, setActive })
    renderNav(containerApi)
    const ongoing = await screen.findByRole('region', { name: 'En curso' })
    fireEvent.click(within(ongoing).getByRole('button', { name: /org\/repo:2/ }))
    expect(updateParameters).toHaveBeenCalledWith({ panel: 'review', reviewKey: 'org/repo:2' })
    expect(setActive).toHaveBeenCalled()
    expect(addPanel).not.toHaveBeenCalled()
  })

  it('si la ficha no existe, la abre con id review y la clave en los params', async () => {
    mockLists()
    const { addPanel, api: containerApi } = dock()
    renderNav(containerApi)
    const ongoing = await screen.findByRole('region', { name: 'En curso' })
    fireEvent.click(within(ongoing).getByRole('button', { name: /org\/repo:1/ }))
    expect(addPanel).toHaveBeenCalledWith(
      expect.objectContaining({
        id: 'review',
        component: 'review',
        params: { panel: 'review', reviewKey: 'org/repo:1' },
      }),
    )
    expect(addPanel.mock.calls.some((call) => String(call[0]?.id).startsWith('review:'))).toBe(false)
  })

  it('el menú abre esa review en otra pestaña y no cambia la ficha principal', async () => {
    mockLists()
    const updateParameters = vi.fn()
    const setActive = vi.fn()
    const { addPanel, api: containerApi } = dock({ updateParameters, setActive })
    renderNav(containerApi)
    const ongoing = await screen.findByRole('region', { name: 'En curso' })
    const row = within(ongoing).getByRole('button', { name: /org\/repo:2/ })
    fireEvent.contextMenu(row)
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Abrir en pestaña nueva' }))
    expect(addPanel).toHaveBeenCalledWith(
      expect.objectContaining({
        id: 'review:org/repo:2',
        component: 'review',
        params: { panel: 'review', reviewKey: 'org/repo:2' },
        position: { referencePanel: 'review', direction: 'within' },
      }),
    )
    expect(updateParameters).not.toHaveBeenCalled()
    expect(setActive).not.toHaveBeenCalled()
  })

  it('el teclado abre el mismo menú y deja la ficha principal en su clave', async () => {
    mockLists()
    const updateParameters = vi.fn()
    const setActive = vi.fn()
    const { addPanel, api: containerApi } = dock({ updateParameters, setActive })
    renderNav(containerApi)
    const finished = await screen.findByRole('region', { name: 'Últimas terminadas' })
    const row = within(finished).getByRole('button', { name: /org\/repo:7/ })
    fireEvent.keyDown(row, { key: 'F10', shiftKey: true })
    fireEvent.click(await screen.findByRole('menuitem', { name: 'Abrir en pestaña nueva' }))
    expect(addPanel).toHaveBeenCalledWith(
      expect.objectContaining({
        id: 'review:org/repo:7',
        component: 'review',
        params: { panel: 'review', reviewKey: 'org/repo:7' },
      }),
    )
    expect(updateParameters).not.toHaveBeenCalled()
  })

  it('mientras carga, el hueco tiene la forma de la lista', () => {
    vi.mocked(api.get).mockImplementation(() => new Promise(() => {}))
    renderNav()
    const shell = screen.getByRole('status', { name: 'Cargando reviews' })
    expect(shell).toHaveAttribute('aria-busy', 'true')
    expect(shell.querySelectorAll('.reviews-nav__row--skeleton')).toHaveLength(6)
    expect(shell.querySelectorAll('.reviews-nav__head .ant-skeleton-input')).toHaveLength(1)
    expect(shell.querySelector('.ant-spin')).toBeNull()
  })

  it('si la lectura falla, dice el motivo y reintenta', async () => {
    vi.mocked(api.get).mockRejectedValue(new ApiError(503, { detail: 'redis caído' }))
    renderNav()
    expect(await screen.findByText('redis caído')).toBeTruthy()
    mockLists()
    fireEvent.click(screen.getByRole('button', { name: 'Reintentar' }))
    expect(await screen.findByRole('region', { name: 'En curso' })).toBeTruthy()
    expect(screen.queryByText('redis caído')).toBeNull()
  })

  it('al encolar, vuelve a leer el listado', async () => {
    mockLists()
    renderNav()
    await screen.findByRole('region', { name: 'En curso' })
    const before = vi.mocked(api.get).mock.calls.length
    await act(async () => {
      window.dispatchEvent(new Event(REVIEWS_REFRESH))
    })
    expect(vi.mocked(api.get).mock.calls.length).toBeGreaterThan(before)
  })
})
