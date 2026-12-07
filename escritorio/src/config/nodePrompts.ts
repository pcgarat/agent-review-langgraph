import type { DraftValue } from '@/config/draft'
import type { NodeId } from '@/config/nodes'

export interface RoleText {
  system?: string
  instructions?: string
  /** Guía de una persona: el markdown que viaja en el sistema (059). */
  guide?: string
  /** Un documento anterior a la 0019 puede traerla. La ficha no la edita. */
  persona?: string
}

/** Lo que edita la ficha de una persona. El verificador, el corrector y `cli` no. */
export type EditedKey = 'guide'

const DOCUMENT_ROLES: readonly NodeId[] = ['verifier', 'fixer', 'cli']

export function isPersona(id: NodeId): boolean {
  return !DOCUMENT_ROLES.includes(id)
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
  if (isPersona(id)) return { guide: current.guide ?? seed.guide }
  return {
    system: current.system ?? seed.system,
    instructions: current.instructions ?? seed.instructions,
  }
}

/** «Restaurar valores»: el texto de fábrica de la ficha, y el sistema y el prompt que ya se veían. */
export function restoredRoleText(shown: RoleText, seed: RoleText, key: EditedKey): RoleText {
  return { ...shown, [key]: seed[key] }
}

/** El botón de restaurar solo se enciende si lo publicado no es la fábrica. */
export function editedAway(shown: RoleText, seed: RoleText, key: EditedKey): boolean {
  return (shown[key] ?? '') !== (seed[key] ?? '')
}

export function withRoleText(
  document: NodePromptDocument | null,
  id: NodeId,
  patch: RoleText,
): string {
  const current = roleText(document, id)
  const body: RoleText = isPersona(id)
    ? { guide: patch.guide ?? current.guide }
    : {
        system: patch.system ?? current.system,
        instructions: patch.instructions ?? current.instructions,
      }
  const next: NodePromptDocument = { ...(document ?? {}), [id]: body }
  return JSON.stringify(next, null, 2)
}
