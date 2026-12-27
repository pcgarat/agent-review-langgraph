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

import { ApiError } from '@/api/client'
import { PushBranch } from '@/panels/desk/PushBranch'

const harness = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn() }))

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

describe('subir la rama', () => {
  beforeEach(() => {
    harness.get.mockReset()
    harness.post.mockReset()
    harness.get.mockResolvedValue({
      branch: 'trabajo',
      head: 'abc1234def',
      remote: 'origin',
      upstream: 'origin/trabajo',
      commits: [{ sha: 'abc1234', subject: 'chore(eval): hacer oficial la grabación de s-reembolso (gr-1)' }],
      files: ['tests/eval/gold/s-reembolso/recorded.json'],
      ahead: 1,
      behind: 0,
      dirty: false,
      set_upstream: false,
      agent: true,
      can_push: true,
      reason: '',
    })
  })

  it('enseña los commits y pide confirmación antes de subir', async () => {
    render(
      <ConfigProvider>
        <App>
          <PushBranch />
        </App>
      </ConfigProvider>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Subir la rama' }))
    expect(await screen.findByText(/chore\(eval\): hacer oficial/)).toBeTruthy()
    harness.post.mockResolvedValueOnce({ branch: 'trabajo', pushed: 1 })
    fireEvent.click(screen.getByRole('button', { name: 'Subir' }))
    await waitFor(() =>
      expect(harness.post).toHaveBeenCalledWith('/api/eval/push', {
        confirm: true,
        branch: 'trabajo',
        head: 'abc1234def',
      }),
    )
    expect(await screen.findByText(/Se subió trabajo/)).toBeTruthy()
  })

  it('si se corta la espera no dice que falló', async () => {
    render(
      <ConfigProvider>
        <App>
          <PushBranch />
        </App>
      </ConfigProvider>,
    )
    fireEvent.click(screen.getByRole('button', { name: 'Subir la rama' }))
    await screen.findByText(/chore\(eval\): hacer oficial/)
    harness.post.mockRejectedValueOnce(new ApiError(504, { detail: 'stack-status no llegó a contestar' }))
    fireEvent.click(screen.getByRole('button', { name: 'Subir' }))
    expect(await screen.findByText('No se sabe si la rama se subió')).toBeTruthy()
    expect(screen.queryByText('No se pudo subir')).toBeNull()
  })
})
