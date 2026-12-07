import type { DraftValue } from '@/config/draft'
import type { NodeId } from '@/config/nodes'

export interface RoleText {
  system?: string
  instructions?: string
  /** Lente de una persona: viaja en el sistema, detrás de `system` (048 D5). */
  lens?: string
  /** Documento del verificador, del corrector y de `cli`. El modelo no lo recibe. */
  persona?: string
}

/** Lo que edita la ficha: la lente en las personas, el documento en el resto. */
export type EditedKey = 'lens' | 'persona'

const DOCUMENT_ROLES: readonly NodeId[] = ['verifier', 'fixer', 'cli']

export function editedKey(id: NodeId): EditedKey {
  return DOCUMENT_ROLES.includes(id) ? 'persona' : 'lens'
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
    ...(editedKey(id) === 'lens'
      ? { lens: current.lens ?? seed.lens }
      : { persona: current.persona ?? seed.persona }),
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
  const body: RoleText = { ...roleText(document, id), ...patch }
  // Una persona no lleva `persona`: el servidor la rechaza desde 048.
  if (editedKey(id) === 'lens') delete body.persona
  const next: NodePromptDocument = { ...(document ?? {}), [id]: body }
  return JSON.stringify(next, null, 2)
}
