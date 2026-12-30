/** Respuestas simuladas del analista (090 AN11), con la forma del contrato de la API. */
import type { AnalystList, AnalystSession } from '@/panels/desk/analyst'

export function analystSession(overrides: Partial<AnalystSession> = {}): AnalystSession {
  return {
    id: 'an-1a2b3c4d',
    state: 'trabajando',
    closed: false,
    actor: 'ana',
    created_at: '2026-12-28T09:00:00+00:00',
    started_at: '2026-12-28T09:01:00+00:00',
    finished_at: null,
    request: { run_id: 'ev-11111111', node: 'verifier', max_calls: 200, timeout_s: 7200, model: '' },
    usage: { calls: 12, prompt_tokens: 0, completion_tokens: 0 },
    title: '',
    summary: '',
    pr_url: '',
    protected: [],
    error: '',
    tried: [],
    ...overrides,
  }
}

export function analystList(overrides: Partial<AnalystList> = {}): AnalystList {
  return {
    sessions: [],
    active: null,
    nodes: ['orchestrator', 'correctness', 'verifier', 'seams'],
    limits: { max_calls: 200, timeout_s: 7200, daily_max_calls: 600, calls_today: 12, model: '' },
    ...overrides,
  }
}
