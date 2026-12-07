class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver

import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { BandejaItem, BandejaView } from '@/panels/desk/bandeja'
import { BandejaNav } from '@/panels/desk/BandejaNav'
import { resetBandejaState } from '@/panels/desk/bandejaStore'
import { decisionSelection } from '@/panels/desk/decisionSelection'
import type { PanelParams } from '@/workspace/registry'

const client = vi.hoisted(() => ({
  api: {
    get: vi.fn(),
    post: vi.fn(),
    del: vi.fn(),
  },
}))

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>()
  return { ...actual, api: client.api }
})

function pause(partial: Partial<BandejaItem> & Pick<BandejaItem, 'review_key' | 'pause_id' | 'pr_id'>): BandejaItem {
  return {
    repo: 'acme/demo',
    pause_kind: null,
    created_at: '2026-12-07T10:00:00+00:00',
    pending: [],
    ...partial,
  }
}

function view(items: BandejaItem[]): BandejaView {
  return { teams_enabled: false, items }
}

function renderNav(containerApi: {
  hasMaximizedGroup: () => boolean
  exitMaximizedGroup: () => void
  getPanel: (id: string) => unknown
  addPanel: (panel: unknown) => void
}) {
  const setTitle = vi.fn()
  render(
    <ConfigProvider>
      <App>
        <BandejaNav
          {...({
            api: { id: 'bandeja', title: 'Bandeja', setTitle },
            containerApi,
            params: { panel: 'bandeja' },
          } as unknown as IDockviewPanelProps<PanelParams>)}
        />
      </App>
    </ConfigProvider>,
  )
  return { setTitle }
}

function dock(getPanel: (id: string) => unknown = () => undefined) {
  return {
    hasMaximizedGroup: () => false,
    exitMaximizedGroup: vi.fn(),
    getPanel,
    addPanel: vi.fn(),
  }
}

describe('bandeja', () => {
  beforeEach(() => {
    client.api.get.mockReset()
    resetBandejaState()
  })

  it('deja fuera las pausas de fix y el título cuenta las humanas', async () => {
    client.api.get.mockResolvedValue(
      view([
        pause({ review_key: 'acme/demo:41:a:panel', pause_id: 'h1', pr_id: 41 }),
        pause({ review_key: 'acme/demo:42:b:panel', pause_id: 'h2', pr_id: 42, pause_kind: 'publication' }),
        pause({ review_key: 'acme/demo:90:c:panel', pause_id: 'f1', pr_id: 90, pause_kind: 'fix' }),
        pause({ review_key: 'acme/demo:91:d:panel', pause_id: 'f2', pr_id: 91, kind: 'fix' }),
      ]),
    )
    const { setTitle } = renderNav(dock())

    expect(await screen.findByRole('button', { name: /#41\b/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /#42\b/ })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /#90\b/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /#91\b/ })).not.toBeInTheDocument()
    await waitFor(() => expect(setTitle).toHaveBeenCalledWith('Bandeja (2)'))
    for (const call of setTitle.mock.calls) {
      expect(call[0]).toBe('Bandeja (2)')
    }
  })

  it('sin pausas humanas dice que no hay decisiones esperando', async () => {
    client.api.get.mockResolvedValue(
      view([pause({ review_key: 'acme/demo:90:c:panel', pause_id: 'f1', pr_id: 90, pause_kind: 'fix' })]),
    )
    const { setTitle } = renderNav(dock())

    expect(await screen.findByText('No hay decisiones esperando.')).toBeInTheDocument()
    await waitFor(() => expect(setTitle).toHaveBeenCalledWith('Bandeja (0)'))
  })

  it('si la lectura falla, se puede reintentar', async () => {
    client.api.get.mockRejectedValueOnce(new Error('Sin Redis')).mockResolvedValueOnce(view([]))
    renderNav(dock())

    expect(await screen.findByText('Sin Redis')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Reintentar' }))
    expect(await screen.findByText('No hay decisiones esperando.')).toBeInTheDocument()
  })

  it('elegir una pausa activa la ficha que ya existe', async () => {
    client.api.get.mockResolvedValue(view([pause({ review_key: 'acme/demo:41:a:panel', pause_id: 'h1', pr_id: 41 })]))
    const setActive = vi.fn()
    const container = dock((id) => (id === 'decision' ? { id: 'decision', api: { setActive } } : undefined))
    renderNav(container)

    fireEvent.click(await screen.findByRole('button', { name: /#41\b/ }))
    expect(setActive).toHaveBeenCalledTimes(1)
    expect(container.addPanel).not.toHaveBeenCalled()
    expect(decisionSelection()).toEqual({ reviewKey: 'acme/demo:41:a:panel', pauseId: 'h1' })
  })

  it('si la ficha no está, la abre sin meter la clave en los params', async () => {
    client.api.get.mockResolvedValue(view([pause({ review_key: 'acme/demo:41:a:panel', pause_id: 'h1', pr_id: 41 })]))
    const container = dock((id) => (id === 'review' ? { id: 'review' } : undefined))
    renderNav(container)

    fireEvent.click(await screen.findByRole('button', { name: /#41\b/ }))
    expect(container.addPanel).toHaveBeenCalledWith(
      expect.objectContaining({
        id: 'decision',
        component: 'decision',
        params: { panel: 'decision' },
        position: { referencePanel: 'review', direction: 'within' },
      }),
    )
    const added = container.addPanel.mock.calls[0]?.[0] as { params: object }
    expect(added.params).not.toHaveProperty('reviewKey')
    expect(decisionSelection()).toEqual({ reviewKey: 'acme/demo:41:a:panel', pauseId: 'h1' })
  })
})
