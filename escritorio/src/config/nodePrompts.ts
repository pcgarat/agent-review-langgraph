import type { DraftValue } from '@/config/draft'
import type { NodeId } from '@/config/nodes'

export interface RoleText {
  system?: string
  instructions?: string
  /** Documento que enseña la ficha. El modelo no lo recibe. */
  persona?: string
}

export type NodePromptDocument = Partial<Record<NodeId, RoleText>>

export function parseNodePrompts(value: DraftValue | undefined): NodePromptDocument | null {
  if (typeof value !== 'string' || value.trim() === '') return null
  try {
    const parsed: unknown = JSON.parse(value)
    if (parsed === null || typeof parsed !== 'object' || Array.isArray(parsed)) return null
    return parsed as NodePromptDocument
  } catch {
    return null
  }
}

export function roleText(document: NodePromptDocument | null, id: NodeId): RoleText {
  return document?.[id] ?? {}
}

/** Texto que pinta la ficha. Si el rol no está publicado, el de fábrica. */
export function shownRoleText(
  document: NodePromptDocument | null,
  factory: NodePromptDocument | null,
  id: NodeId,
): RoleText {
  const current = document?.[id]
  const seed = roleText(factory, id)
  if (current === undefined) return seed
  return {
    system: current.system ?? seed.system,
    instructions: current.instructions ?? seed.instructions,
    persona: current.persona ?? seed.persona,
  }
}

/** «Restaurar valores»: el markdown de fábrica, y el sistema y el prompt que ya se veían. */
export function restoredRoleText(shown: RoleText, seed: RoleText): RoleText {
  return { ...shown, persona: seed.persona }
}

/** El botón de restaurar solo se enciende si el markdown publicado no es el fichero. */
export function personaAway(shown: RoleText, seed: RoleText): boolean {
  return (shown.persona ?? '') !== (seed.persona ?? '')
}

export function withRoleText(
  document: NodePromptDocument | null,
  id: NodeId,
  patch: RoleText,
): string {
  const next: NodePromptDocument = { ...(document ?? {}), [id]: { ...roleText(document, id), ...patch } }
  return JSON.stringify(next, null, 2)
}
