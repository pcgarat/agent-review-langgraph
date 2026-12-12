import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'
import { beforeEach, describe, expect, it, vi } from 'vitest'

import { EvalNav } from '@/panels/desk/EvalNav'

const harness = vi.hoisted(() => ({
  mode: 'live' as 'live' | 'example',
  get: vi.fn(),
}))

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client')
  return {
    ...actual,
    api: {
      get: (...args: unknown[]) => harness.get(...args),
      post: vi.fn(),
      del: vi.fn(),
    },
  }
})

vi.mock('@/config/workspace', () => ({
  useWorkspace: () => ({ mode: harness.mode }),
}))

describe('EvalNav', () => {
  beforeEach(() => {
    harness.mode = 'live'
    harness.get.mockReset()
  })

  it('abre la corrida en una pestaña', async () => {
    harness.get.mockResolvedValue({
      runs: [{ id: 'ev-abc', created_at: null, mode: 'muestra', command: 'launch', conclusion: 'muestra', commit: '' }],
    })
    const addPanel = vi.fn()
    render(
      <ConfigProvider>
        <App>
          <EvalNav
            api={{} as never}
            containerApi={{ getPanel: () => undefined, addPanel } as never}
            params={{ panel: 'evaluaciones' }}
          />
        </App>
      </ConfigProvider>,
    )
    const button = await screen.findByRole('button', { name: /muestra/ })
    fireEvent.click(button)
    await waitFor(() => {
      expect(addPanel).toHaveBeenCalledWith(
        expect.objectContaining({ id: 'eval:ev-abc', component: 'eval' }),
      )
    })
  })
})
