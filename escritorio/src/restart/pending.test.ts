import { api } from '@/api/client'
import type { PendingService } from '@/api/types'
import {
  applyRestarts,
  getPending,
  previewRestarts,
  refreshPending,
  resetPending,
  restartPlan,
} from '@/restart/pending'

import { launchStack } from '@/stackLog/launch'

vi.mock('@/stackLog/launch', () => ({ launchStack: vi.fn(async () => 'ok') }))

const worker: PendingService = {
  name: 'worker',
  action: 'recreate',
  restartable: true,
  reasons: [{ kind: 'env', name: 'VCS_PROVIDER' }],
}
const api_: PendingService = {
  name: 'api',
  action: 'restart',
  restartable: true,
  reasons: [{ kind: 'dial', name: 'github_repo' }],
}
const web: PendingService = {
  name: 'web',
  action: 'restart',
  restartable: false,
  reasons: [{ kind: 'dial', name: 'progress_key' }],
}

afterEach(() => {
  vi.restoreAllMocks()
  resetPending()
})

describe('reinicio pendiente', () => {
  it('previewRestarts agrupa los diales por servicio', () => {
    const preview = previewRestarts(['github_repo', 'progress_key', 'llm_max_findings'], {
      github_repo: ['worker'],
      progress_key: ['web', 'worker'],
    })
    expect([...preview.entries()]).toEqual([
      ['web', ['progress_key']],
      ['worker', ['github_repo', 'progress_key']],
    ])
    expect(previewRestarts(['github_repo'], undefined).size).toBe(0)
  })

  it('restartPlan recrea si hay entorno, reinicia el resto y deja web a mano', () => {
    expect(restartPlan([worker, api_, web])).toEqual({
      recreate: true,
      restart: ['api'],
      manual: ['web'],
    })
    expect(restartPlan([api_]).recreate).toBe(false)
  })

  it('un fallo al preguntar no inventa un aviso', async () => {
    vi.spyOn(api, 'get').mockRejectedValue(new Error('caído'))
    await refreshPending()
    expect(getPending().services).toEqual([])
  })

  it('applyRestarts recrea, reinicia uno a uno y vuelve a preguntar', async () => {
    const get = vi
      .spyOn(api, 'get')
      .mockResolvedValueOnce({ available: true, services: [worker, api_, web] })
      .mockResolvedValueOnce({ available: true, services: [web] })
    const post = vi.spyOn(api, 'post').mockResolvedValue({})
    await refreshPending()
    const result = await applyRestarts()
    expect(result).toEqual({ launch: 'ok', restarted: ['api'], failed: [], skipped: [] })
    expect(post).toHaveBeenCalledTimes(1)
    expect(post).toHaveBeenCalledWith('/api/stack/api/restart', {})
    expect(get).toHaveBeenCalledTimes(2)
    expect(getPending().services).toEqual([web])
    expect(getPending().busy).toBe(false)
  })

  it('una respuesta que llega tarde no pisa a la más nueva', async () => {
    let answerOld: (value: unknown) => void = () => undefined
    vi.spyOn(api, 'get')
      .mockImplementationOnce(() => new Promise((resolve) => (answerOld = resolve)))
      .mockResolvedValueOnce({ available: true, services: [web] })
    const old = refreshPending()
    await refreshPending()
    answerOld({ available: true, services: [worker, api_, web] })
    await old
    expect(getPending().services).toEqual([web])
  })

  it('si el arranque no acaba bien, no reinicia nada', async () => {
    vi.mocked(launchStack).mockResolvedValueOnce('busy')
    vi.spyOn(api, 'get')
      .mockResolvedValueOnce({ available: true, services: [worker, api_] })
      .mockResolvedValueOnce({ available: true, services: [worker, api_] })
    const post = vi.spyOn(api, 'post').mockResolvedValue({})
    await refreshPending()
    const result = await applyRestarts()
    expect(result).toEqual({ launch: 'busy', restarted: [], failed: [], skipped: ['api'] })
    expect(post).not.toHaveBeenCalled()
    expect(getPending().busy).toBe(false)
  })
})
