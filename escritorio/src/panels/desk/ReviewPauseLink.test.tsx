import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'
import type { ReactNode } from 'react'
import type { DockviewApi } from 'dockview-react'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import type { BandejaItem, BandejaView } from '@/panels/desk/bandeja'
import { resetBandejaState } from '@/panels/desk/bandejaStore'
import { decisionSelection, resetDecisionSelection } from '@/panels/desk/decisionSelection'
import { ReviewPauseLink, type ReviewPauseDetail } from '@/panels/desk/ReviewPauseLink'
import { clearReviewSession, publishReviewSession, type ReviewSession } from '@/panels/desk/reviewSession'

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver

const client = vi.hoisted(() => ({
  api: { get: vi.fn(), post: vi.fn(), del: vi.fn() },
}))

vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>()
  return { ...actual, api: client.api }
})

const KEY = 'acme/demo:7:abc:panel'

function detail(partial: {
  pause_kind?: string | null
  pausedKind?: string | null
  review_key?: string
}): ReviewPauseDetail {
  return {
    review_key: partial.review_key ?? KEY,
    trace: partial.pause_kind === undefined ? null : { pause_kind: partial.pause_kind },
    paused: partial.pausedKind === undefined ? null : { kind: partial.pausedKind },
  }
}

function renderLink(node: ReactNode) {
  return render(
    <ConfigProvider>
      <App>{node}</App>
    </ConfigProvider>,
  )
}

function dock() {
  const setActive = vi.fn()
  const api = {
    hasMaximizedGroup: () => false,
    exitMaximizedGroup: vi.fn(),
    getPanel: (id: string) => (id === 'decision' ? { id, api: { setActive } } : undefined),
    addPanel: vi.fn(),
  }
  return { api: api as unknown as DockviewApi, setActive }
}

function Host({ containerApi, children }: { containerApi: DockviewApi; children: ReactNode }) {
  void containerApi
  return <div>{children}</div>
}

function pause(partial: Partial<BandejaItem> & Pick<BandejaItem, 'review_key' | 'pause_id'>): BandejaItem {
  return {
    repo: 'acme/demo',
    pr_id: 7,
    pause_kind: null,
    created_at: '2026-12-07T10:00:00+00:00',
    pending: [],
    ...partial,
  }
}

describe('salto a la decisión', () => {
  beforeEach(() => {
    client.api.get.mockReset()
    client.api.post.mockReset()
    resetBandejaState()
    resetDecisionSelection()
    clearReviewSession()
  })

  it('la sesión publicada enseña el salto solo si la pausa es humana', () => {
    publishReviewSession({
      reviewKey: KEY,
      detail: {
        trace: { state: 'paused', pause_kind: 'human' },
        paused: { kind: 'human' },
      } as unknown as ReviewSession['detail'],
    })
    const { rerender } = renderLink(<ReviewPauseLink />)
    expect(screen.getByRole('button', { name: 'Hay una decisión esperando' })).toBeInTheDocument()

    publishReviewSession({
      reviewKey: KEY,
      detail: {
        trace: { state: 'paused', pause_kind: 'fix' },
        paused: { kind: 'fix' },
      } as unknown as ReviewSession['detail'],
    })
    rerender(
      <ConfigProvider>
        <App>
          <ReviewPauseLink />
        </App>
      </ConfigProvider>,
    )
    expect(screen.queryByRole('button', { name: 'Hay una decisión esperando' })).not.toBeInTheDocument()
  })

  it('con pausa humana hay enlace', () => {
    const { rerender } = renderLink(<ReviewPauseLink reviewKey={KEY} detail={detail({ pause_kind: 'human' })} />)
    expect(screen.getByRole('button', { name: 'Hay una decisión esperando' })).toBeInTheDocument()

    rerender(
      <ConfigProvider>
        <App>
          <ReviewPauseLink reviewKey={KEY} detail={detail({ pause_kind: null, pausedKind: 'human' })} />
        </App>
      </ConfigProvider>,
    )
    expect(screen.getByRole('button', { name: 'Hay una decisión esperando' })).toBeInTheDocument()

    rerender(
      <ConfigProvider>
        <App>
          <ReviewPauseLink reviewKey={KEY} humanPause />
        </App>
      </ConfigProvider>,
    )
    expect(screen.getByRole('button', { name: 'Hay una decisión esperando' })).toBeInTheDocument()
  })

  it('con pausa de fix no hay enlace', () => {
    const { rerender } = renderLink(
      <ReviewPauseLink reviewKey={KEY} detail={detail({ pause_kind: 'fix', pausedKind: 'fix' })} />,
    )
    expect(screen.queryByRole('button', { name: 'Hay una decisión esperando' })).not.toBeInTheDocument()

    rerender(
      <ConfigProvider>
        <App>
          <ReviewPauseLink reviewKey={KEY} detail={detail({ pause_kind: 'human', pausedKind: 'fix' })} />
        </App>
      </ConfigProvider>,
    )
    expect(screen.queryByRole('button', { name: 'Hay una decisión esperando' })).not.toBeInTheDocument()

    rerender(
      <ConfigProvider>
        <App>
          <ReviewPauseLink reviewKey={KEY} humanPause={{ kind: 'fix' }} />
        </App>
      </ConfigProvider>,
    )
    expect(screen.queryByRole('button', { name: 'Hay una decisión esperando' })).not.toBeInTheDocument()
  })

  it('sin pausa no hay enlace', () => {
    const { rerender } = renderLink(<ReviewPauseLink reviewKey={KEY} detail={detail({ pause_kind: null })} />)
    expect(screen.queryByRole('button', { name: 'Hay una decisión esperando' })).not.toBeInTheDocument()

    rerender(
      <ConfigProvider>
        <App>
          <ReviewPauseLink reviewKey={KEY} />
        </App>
      </ConfigProvider>,
    )
    expect(screen.queryByRole('button', { name: 'Hay una decisión esperando' })).not.toBeInTheDocument()

    rerender(
      <ConfigProvider>
        <App>
          <ReviewPauseLink />
        </App>
      </ConfigProvider>,
    )
    expect(screen.queryByRole('button', { name: 'Hay una decisión esperando' })).not.toBeInTheDocument()
  })

  it('abre la ficha de esa review y no envía la decisión', async () => {
    const view: BandejaView = {
      teams_enabled: false,
      items: [
        pause({ review_key: 'acme/demo:1:a:panel', pause_id: 'otra' }),
        pause({ review_key: KEY, pause_id: 'fix-1', pause_kind: 'fix' }),
        pause({ review_key: KEY, pause_id: 'p9' }),
      ],
    }
    client.api.get.mockResolvedValue(view)
    const { api, setActive } = dock()
    renderLink(
      <Host containerApi={api}>
        <ReviewPauseLink reviewKey={KEY} humanPause />
      </Host>,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Hay una decisión esperando' }))

    await waitFor(() => expect(decisionSelection()).toEqual({ reviewKey: KEY, pauseId: 'p9' }))
    expect(setActive).toHaveBeenCalledTimes(1)
    expect(client.api.post).not.toHaveBeenCalled()
    expect(client.api.get).toHaveBeenCalledWith('/api/bandeja')
  })
})
