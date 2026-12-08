import adversarial from '../../../image/claude/skills/ce-code-review/references/personas/adversarial-reviewer.md?raw'
import agentNative from '../../../image/claude/skills/ce-code-review/references/personas/agent-native-reviewer.md?raw'
import apiContract from '../../../image/claude/skills/ce-code-review/references/personas/api-contract-reviewer.md?raw'
import correctness from '../../../image/claude/skills/ce-code-review/references/personas/correctness-reviewer.md?raw'
import dataMigration from '../../../image/claude/skills/ce-code-review/references/personas/data-migration-reviewer.md?raw'
import deployment from '../../../image/claude/skills/ce-code-review/references/personas/deployment-verification-agent.md?raw'
import julik from '../../../image/claude/skills/ce-code-review/references/personas/julik-frontend-races-reviewer.md?raw'
import learnings from '../../../image/claude/skills/ce-code-review/references/personas/learnings-researcher.md?raw'
import maintainability from '../../../image/claude/skills/ce-code-review/references/personas/maintainability-reviewer.md?raw'
import performance from '../../../image/claude/skills/ce-code-review/references/personas/performance-reviewer.md?raw'
import previousComments from '../../../image/claude/skills/ce-code-review/references/personas/previous-comments-reviewer.md?raw'
import projectStandards from '../../../image/claude/skills/ce-code-review/references/personas/project-standards-reviewer.md?raw'
import reliability from '../../../image/claude/skills/ce-code-review/references/personas/reliability-reviewer.md?raw'
import security from '../../../image/claude/skills/ce-code-review/references/personas/security-reviewer.md?raw'
import swiftIos from '../../../image/claude/skills/ce-code-review/references/personas/swift-ios-reviewer.md?raw'
import testing from '../../../image/claude/skills/ce-code-review/references/personas/testing-reviewer.md?raw'
import arch from '../../../src/agent_review/personas/arch.md?raw'
import cli from '../../../src/agent_review/personas/cli.md?raw'
import fixer from '../../../src/agent_review/personas/fixer.md?raw'
import verifier from '../../../src/agent_review/personas/verifier.md?raw'

import type { NodeId } from '@/config/nodes'

/**
 * Markdown de cada rol. El de las personas es el de la skill `ce-code-review`: la ayuda lo
 * enseña en solo lectura. La ficha edita ese markdown y el modelo lo recibe (059).
 * El del verificador, el corrector y `cli` solo se enseña aquí.
 */
export const PERSONA_TEXTS: Partial<Record<NodeId, string>> = {
  arch,
  correctness,
  security,
  project_standards: projectStandards,
  testing,
  maintainability,
  performance,
  api_contract: apiContract,
  data_migration: dataMigration,
  reliability,
  adversarial,
  previous_comments: previousComments,
  julik_frontend_races: julik,
  swift_ios: swiftIos,
  agent_native: agentNative,
  learnings,
  deployment_verification: deployment,
  verifier,
  fixer,
  cli,
}
