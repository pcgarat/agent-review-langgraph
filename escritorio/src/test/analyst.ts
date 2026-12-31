/** Respuestas simuladas del analista (090 AN11), con la forma del contrato de la API. */
import type { AnalystList, AnalystSession, JudgeResult } from '@/panels/desk/analyst'

export function analystSession(overrides: Partial<AnalystSession> = {}): AnalystSession {
  return {
    id: 'an-1a2b3c4d',
    state: 'trabajando',
    closed: false,
    actor: 'ana',
    created_at: '2026-12-28T09:00:00+00:00',
    started_at: '2026-12-28T09:01:00+00:00',
    finished_at: null,
    request: { run_id: 'ev-11111111', node: 'verifier', max_calls: 200, timeout_s: 7200, model: '', judge_max_calls: 400, origin: 'mano', autonomy: 'propone' },
    usage: { calls: 12, prompt_tokens: 0, completion_tokens: 0 },
    judge_calls: 0,
    verdict: null,
    applied: null,
    title: '',
    summary: '',
    pr_url: '',
    protected: [],
    error: '',
    tried: [],
    ...overrides,
  }
}

export function judgeResult(overrides: Partial<JudgeResult> = {}): JudgeResult {
  return {
    verdict: 'mejora',
    reason: '',
    seen: {
      verdict: 'mejora',
      cases: 7,
      labels: 24,
      reason: '',
      current: { recall: 0.5, precision: 0.2, trampas: 4 },
      candidate: { recall: 0.75, precision: 0.3, trampas: 2.3333 },
      noise: { recall: 0.04, precision: 0.02, trampas: 1 },
    },
    held: {
      verdict: 'mejora',
      cases: 5,
      labels: 11,
      reason: '',
      current: { recall: 0.4, precision: null, trampas: 3 },
      candidate: { recall: 0.6, precision: 0.25, trampas: 1 },
      noise: { recall: 0.05, trampas: 0.5 },
    },
    passes: 3,
    usage: { calls: 320, prompt_tokens: 0, completion_tokens: 0 },
    proposal: {},
    config_revision: 58,
    ...overrides,
  }
}

export function analystList(overrides: Partial<AnalystList> = {}): AnalystList {
  return {
    sessions: [],
    cases: ['s-reintento'],
    active: null,
    nodes: ['orchestrator', 'correctness', 'verifier', 'seams'],
    limits: { max_calls: 200, timeout_s: 7200, daily_max_calls: 600, calls_today: 12, judge_max_calls: 500, model: '', autonomy: 'propone', launch: 'mano', launch_hour: 2 },
    ...overrides,
  }
}
