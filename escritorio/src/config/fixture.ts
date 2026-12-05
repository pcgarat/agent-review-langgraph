import type { ConfigDocument } from '@/api/types'

import { PERSONA_TEXTS } from '@/config/personaTexts'
import { NODE_SPECS } from '@/config/nodes'

const PERSONA_PROMPTS = Object.fromEntries(
  NODE_SPECS.filter((spec) => spec.node === 'reviewer' && spec.engine === 'llm').map((spec) => [
    spec.id,
    {
      system: `Revisor de ${spec.title.toLowerCase()}.`,
      instructions: 'Devuelve {"findings": []} y como máximo {max_findings}.',
      persona: PERSONA_TEXTS[spec.id],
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
      persona: PERSONA_TEXTS.verifier,
    },
    fixer: {
      system: 'Corrector.',
      instructions: 'Devuelve {"start_line": 0}.',
      persona: PERSONA_TEXTS.fixer,
    },
    cli: {
      instructions: '/ce-code-review mode:agent base:{base_sha}',
      persona: PERSONA_TEXTS.cli,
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
  deployment: {
    announced: true,
    items: [
      {
        name: 'log_level',
        label: 'Nivel de log',
        help: 'Cuánto detalle escriben los procesos. No cambia lo que hace una revisión.',
        section: 'entorno',
        group: 'Proceso',
        kind: 'value',
        value: 'INFO',
      },
      {
        name: 'database_url',
        label: 'Base de datos',
        help: 'Postgres de las revisiones y de lo publicado. La contraseña no se muestra.',
        section: 'entorno',
        group: 'Datos',
        kind: 'value',
        value: 'postgresql://reviews:***@postgres:5432/reviews',
      },
      {
        name: 'llm_api_key',
        label: 'Clave del modelo',
        help: 'La referencia el registro de modelos. El valor no se muestra.',
        section: 'entorno',
        group: 'Modelo',
        kind: 'secret',
        configured: true,
      },
      {
        name: 'vcs_provider',
        label: 'Proveedor',
        help: 'twg habla con Bitbucket. github habla con la API de GitHub.',
        section: 'repositorio',
        group: 'Proveedor',
        kind: 'value',
        value: 'twg',
      },
      {
        name: 'twg_bbc_token',
        label: 'Token de Bitbucket',
        help: 'Credencial de twg para leer y comentar. El valor no se muestra.',
        section: 'repositorio',
        group: 'Bitbucket',
        kind: 'secret',
        configured: true,
      },
      {
        name: 'panel_port',
        label: 'Puerto',
        help: 'Puerto del panel dentro del contenedor.',
        section: 'panel',
        group: 'Sesión',
        kind: 'value',
        value: '8090',
      },
      {
        name: 'teams_channel_id',
        label: 'Canal',
        help: 'Vacío: vale el primer canal que escriba. Con valor, solo ese.',
        section: 'teams',
        group: 'Canal',
        kind: 'value',
        value: '',
      },
      {
        name: 'claude_runner_url',
        label: 'Dirección',
        help: 'Dónde llama el worker antes de revisar con Claude.',
        section: 'runner',
        group: 'Proceso',
        kind: 'value',
        value: 'http://claude-runner:8098',
      },
      {
        name: 'sandbox_runner_url',
        label: 'Dirección',
        help: 'Dónde se verifican los parches.',
        section: 'sandbox',
        group: 'Ejecución',
        kind: 'value',
        value: 'http://sandbox-runner:8099',
      },
      {
        name: 'expected_tools',
        label: 'Herramientas esperadas',
        help: 'La revisión espera su salida antes de seguir. Separadas por comas.',
        section: 'ingesta',
        group: 'Artefactos',
        kind: 'value',
        value: 'phpstan',
      },
    ],
  },
}
