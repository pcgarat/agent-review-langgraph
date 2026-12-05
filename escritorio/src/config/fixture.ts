import type { ConfigDocument } from '@/api/types'

import { NODE_SPECS } from '@/config/nodes'

const PERSONA_PROMPTS = Object.fromEntries(
  NODE_SPECS.filter((spec) => spec.node === 'persona' && spec.engine === 'llm').map((spec) => [
    spec.id,
    {
      system: `Revisor de ${spec.title.toLowerCase()}.`,
      instructions: 'Devuelve {"findings": []} y como máximo {max_findings}.',
      persona: `# ${spec.title}\n\nEres el revisor de ${spec.title.toLowerCase()}.`,
    },
  ]),
)

const PERSONA_MODELS = Object.fromEntries(
  NODE_SPECS.filter((spec) => spec.engine === 'llm').map((spec) => [spec.model, '']),
)

/** Default del código de cada dial: lo que pone «Valor de fábrica». */
const FACTORY: Record<string, unknown> = {
  review_engine: 'llm',
  claude_model: 'claude',
  ...PERSONA_MODELS,
  claude_timeout_s: 3600,
  claude_max_turns: 0,
  max_autonomy: 'report',
  scope_ignore: '',
  llm_max_findings: 10,
  llm_budget_tokens_per_pr: 2_000_000,
  llm_batch_max_chars: 20_000,
  llm_batch_retries: 2,
  llm_context_max_chars: 40_000,
  verifier_max_findings: 5,
  verifier_max_tool_calls: 8,
  verifier_max_context_bytes: 60_000,
  verifier_require_verified_for: 'P0,P1',
  review_tools_roles: '',
  review_tools_max_turns: 4,
  review_tools_max_calls: 8,
  review_tools_max_bytes: 60_000,
  review_tools_grep_mode: 'literal',
  review_tools_read_outline: false,
  review_tools_read_state: false,
  review_tools_truncation_notice: true,
  review_tools_strict_calls: false,
  review_tools_calls_per_turn: 3,
  review_tools_precache_context: true,
  review_tools_io_cache: false,
  node_prompts: {
    ...PERSONA_PROMPTS,
    verifier: {
      system: 'Verificador.',
      instructions: 'Devuelve {"verdict": "unproven"}.',
      persona: '# Verificador\n\nTu trabajo es refutar el hallazgo.',
    },
    fixer: {
      system: 'Corrector.',
      instructions: 'Devuelve {"start_line": 0}.',
      persona: '# Corrector\n\nAplicas un arreglo puntual.',
    },
    cli: {
      instructions: '/ce-code-review mode:agent base:{base_sha}',
      persona: '# Claude\n\nInvocas la skill ce-code-review.',
    },
  },
}

/** Lo publicado en el ejemplo: el documento completo, con un dial cambiado. */
const PUBLISHED: Record<string, unknown> = { ...FACTORY, llm_max_findings: 12 }

/** Documento de ejemplo para ver la ficha sin el servicio. Publicar no sale de la página. */
export const exampleDocument: ConfigDocument = {
  revision: 4,
  actor: 'operador',
  updated_at: '2026-12-04T18:02:00.000Z',
  values: PUBLISHED,
  pins: [{ review_key: 'acme/app/428', revision: 3 }],
  engines: {
    llm: {
      available: true,
      reason: '',
      models: ['deepseek-v4-flash', 'glm5.3-flash'],
      bindings: {
        correctness: 'deepseek-v4-flash',
        security: 'deepseek-v4-flash',
        arch: null,
        verifier: 'glm5.3-flash',
        fixer: 'deepseek-v4-flash',
      },
    },
    claude: {
      available: true,
      reason: '',
      models: {
        claude: { available: true, reason: '', warning: 'sin sesión de Anthropic' },
        'deepseek-v4-flash': { available: true, reason: '', warning: '' },
        'glm5.3-flash': { available: false, reason: 'sin cupo', warning: '' },
      },
    },
    updated_at: '2026-12-04T18:02:00.000Z',
  },
  initial: PUBLISHED,
  factory: FACTORY,
}
