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

import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'

import { ApiError } from '@/api/client'
import { ImproveWithClaude } from '@/panels/desk/ImproveWithClaude'
import { analystList, analystSession } from '@/test/analyst'

const harness = vi.hoisted(() => ({ operador: true, get: vi.fn(), post: vi.fn() }))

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

let list = analystList()
const addPanel = vi.fn()

function show(cases = ['s-reintento']) {
  render(
    <ConfigProvider>
      <App>
        <ImproveWithClaude
          runId="ev-11111111"
          cases={cases}
          containerApi={{ getPanel: () => undefined, addPanel } as never}
        />
      </App>
    </ConfigProvider>,
  )
}

const button = () => screen.getByRole('button', { name: /Mejorar con Claude/ })

async function openDialog() {
  show()
  fireEvent.click(button())
  return screen.findByRole('button', { name: 'Gastar y lanzar' })
}

describe('Mejorar con Claude', () => {
  beforeEach(() => {
    harness.operador = true
    list = analystList()
    addPanel.mockReset()
    harness.post.mockReset()
    harness.get.mockReset()
    harness.get.mockImplementation((path: string) =>
      path === '/api/analyst/sessions' ? Promise.resolve(list) : Promise.reject(new Error(path)),
    )
  })

  it('lanza con los topes a la vista y abre la sesión', async () => {
    harness.post.mockResolvedValue(analystSession())
    const launch = await openDialog()
    expect(screen.getByText('Lo elige Claude')).toBeTruthy()
    expect(screen.getByLabelText('Tope de llamadas')).toHaveValue('200')
    expect(screen.getByLabelText('Tope de tiempo, en minutos')).toHaveValue('120')
    expect(screen.getByText(/12 de 600 llamadas/)).toBeTruthy()
    // Al juez le toca lo que queda del día: 600 − 12 − 200.
    expect(screen.getByText(/hasta 388 llamadas más/)).toBeTruthy()
    expect(harness.post).not.toHaveBeenCalled()
    fireEvent.click(launch)
    await waitFor(() =>
      expect(harness.post).toHaveBeenCalledWith('/api/analyst/sessions', {
        run_id: 'ev-11111111',
        max_calls: 200,
        timeout_s: 7200,
        confirm: true,
      }),
    )
    await waitFor(() =>
      expect(addPanel).toHaveBeenCalledWith(
        expect.objectContaining({
          id: 'analyst:an-1a2b3c4d',
          component: 'analyst',
          params: { panel: 'analyst', sessionId: 'an-1a2b3c4d' },
        }),
      ),
    )
  })

  it.each([
    ['propone', /No aplica nada por su cuenta/, /sin preguntar/],
    ['aplica', /publica los ajustes en Configuración sin preguntar\. El código lo acepta una persona/, /No aplica nada/],
    ['aplica-todo', /sin preguntar y GitHub acepta el PR/, /No aplica nada/],
  ])('con «%s» dice lo que se autoriza al lanzar', async (autonomy, dice, noDice) => {
    list = analystList({ limits: { ...analystList().limits, autonomy } })
    await openDialog()
    expect(screen.getByText(dice)).toBeTruthy()
    expect(screen.queryByText(noDice)).toBeNull()
  })

  it('no deja partir de una medición sin casos del repositorio', async () => {
    show(['de-fuera'])
    fireEvent.click(button())
    expect(await screen.findByText('Claude no puede partir de esta medición')).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Gastar y lanzar' })).toBeNull()
  })

  it('manda el paso elegido y unos topes más bajos; nunca más altos', async () => {
    harness.post.mockResolvedValue(analystSession())
    const launch = await openDialog()
    fireEvent.mouseDown(screen.getByRole('combobox'))
    fireEvent.click(await screen.findByText('Verificación'))
    const calls = screen.getByLabelText('Tope de llamadas')
    fireEvent.change(calls, { target: { value: '999' } })
    fireEvent.blur(calls)
    expect(calls).toHaveValue('200')
    fireEvent.change(calls, { target: { value: '50' } })
    fireEvent.change(screen.getByLabelText('Tope de tiempo, en minutos'), { target: { value: '30' } })
    fireEvent.click(launch)
    await waitFor(() =>
      expect(harness.post).toHaveBeenCalledWith('/api/analyst/sessions', {
        run_id: 'ev-11111111',
        node: 'verifier',
        max_calls: 50,
        timeout_s: 1800,
        confirm: true,
      }),
    )
  })

  it('un lector ve por qué no puede lanzarlo', () => {
    harness.operador = false
    show()
    expect(button()).toBeDisabled()
    expect(screen.getByText('Solo el rol operador puede lanzarlo.')).toBeTruthy()
    fireEvent.click(button())
    expect(harness.get).not.toHaveBeenCalledWith('/api/analyst/sessions')
  })

  it('con una sesión en marcha ofrece abrirla', async () => {
    list = analystList({ active: 'an-99999999' })
    show()
    fireEvent.click(button())
    fireEvent.click(await screen.findByRole('button', { name: 'Abrir la sesión' }))
    expect(screen.queryByRole('button', { name: 'Gastar y lanzar' })).toBeNull()
    expect(addPanel).toHaveBeenCalledWith(expect.objectContaining({ id: 'analyst:an-99999999' }))
    expect(harness.post).not.toHaveBeenCalled()
  })

  it('si otra persona se adelanta, ofrece abrir la suya', async () => {
    harness.post.mockRejectedValue(new ApiError(409, { detail: 'ocupado', code: 'busy', active: 'an-88888888' }))
    fireEvent.click(await openDialog())
    fireEvent.click(await screen.findByRole('button', { name: 'Abrir la sesión' }))
    expect(addPanel).toHaveBeenCalledWith(expect.objectContaining({ id: 'analyst:an-88888888' }))
  })

  it('con el tope de hoy gastado no deja lanzar', async () => {
    list = analystList({ limits: { ...analystList().limits, calls_today: 600 } })
    const launch = await openDialog()
    expect(launch).toBeDisabled()
    expect(screen.getByText('Se ha gastado el tope de hoy')).toBeTruthy()
  })

  it('si el tope se acaba mientras tanto, lo dice con las cifras del servidor', async () => {
    harness.post.mockRejectedValue(
      new ApiError(409, { detail: 'tope', code: 'daily_limit', calls_today: 605, daily_max_calls: 600 }),
    )
    fireEvent.click(await openDialog())
    expect(await screen.findByText('Se ha gastado el tope de hoy')).toBeTruthy()
    expect(screen.getByText(/605 de 600 llamadas/)).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Gastar y lanzar' })).toBeDisabled()
  })

  it('enseña el motivo de una petición rechazada, y no da por fallida una sin respuesta', async () => {
    harness.post.mockRejectedValueOnce(new ApiError(400, { detail: 'esa medición ya no existe' }))
    fireEvent.click(await openDialog())
    expect(await screen.findByText('esa medición ya no existe')).toBeTruthy()
    harness.post.mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Gastar y lanzar' })).toBeEnabled())
    fireEvent.click(screen.getByRole('button', { name: 'Gastar y lanzar' }))
    expect(await screen.findByText(/no se sabe si se lanzó/)).toBeTruthy()
  })
})
