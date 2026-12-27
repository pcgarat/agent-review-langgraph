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

  it('nombra cada medición y la abre en una pestaña con ese nombre', async () => {
    harness.get.mockResolvedValue({
      runs: [
        {
          id: 'ev-abc',
          created_at: '2026-12-24T01:40:00+00:00',
          mode: 'muestra',
          command: 'launch',
          conclusion: 'muestra',
          commit: '',
          config: 'publicada',
          cases: ['l-despensa', 'l-inventario', 'm-pedido', 's-reembolso'],
        },
      ],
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
    // Qué se hizo y sobre qué, el resultado con nombre, la fecha y la configuración (086 D5–D10).
    const button = await screen.findByRole('button', { name: /Reviews completas · 4 casos/ })
    expect(button.textContent).toContain('Solo diagnóstico')
    expect(button.textContent).toMatch(/24 dic 2026/)
    expect(button.textContent).toContain('Configuración en uso')
    fireEvent.click(button)
    await waitFor(() => {
      expect(addPanel).toHaveBeenCalledWith(
        expect.objectContaining({
          id: 'eval:ev-abc',
          component: 'eval',
          title: expect.stringMatching(/^Reviews completas · 4 casos · /),
        }),
      )
    })
  })
})
