/**
 * La propuesta del analista llevada al borrador de Configuración (090 AN15). Es la
 * configuración candidata que midió el juez: solo lo que cambia. Aquí se traduce a
 * diales y se compara con el borrador; publicar sigue siendo de una persona.
 */

import type { ConfigDocument } from '@/api/types'
import { draftOf, isPristine, type Draft, type DraftValue } from '@/config/draft'
import type { ParameterRow } from '@/config/catalog'

/** La forma de `tests/eval/candidatas/*.yaml`. */
export interface Proposal {
  name?: string
  guias?: Record<string, Record<string, string>>
  modelos?: Record<string, string>
  diales?: Record<string, unknown>
}

export interface ProposalChange {
  name: string
  row: ParameterRow
  value: DraftValue
  /** Los roles cuya guía cambia. Vacío si el dial no es el de las guías. */
  roles: string[]
  /** Lo que alguien editó sin publicar y se perdería: esos roles, o el nombre del dial. */
  lost: string[]
}

export interface ProposalPlan {
  /** Los diales que cambiarían en el borrador. Vacío: ya los tiene. */
  changes: ProposalChange[]
  /** Lo que este escritorio no sabe poner: un dial que ya no existe o un JSON a medias. */
  skipped: string[]
}

type Prompts = Record<string, Record<string, string>>

export function hasProposal(proposal: Proposal | undefined): proposal is Proposal {
  return [proposal?.guias, proposal?.modelos, proposal?.diales].some((part) => Object.keys(part ?? {}).length > 0)
}

function objectOf(value: unknown): Prompts | null {
  try {
    const parsed: unknown = typeof value === 'string' ? JSON.parse(value) : value
    return typeof parsed === 'object' && parsed !== null && !Array.isArray(parsed) ? (parsed as Prompts) : null
  } catch {
    return null
  }
}

export function planProposal(
  proposal: Proposal,
  values: Draft,
  document: Pick<ConfigDocument, 'initial' | 'factory'>,
  rows: readonly ParameterRow[],
): ProposalPlan {
  const plan: ProposalPlan = { changes: [], skipped: [] }

  function put(name: string, raw: unknown, guides?: Pick<ProposalChange, 'roles' | 'lost'>) {
    const row = rows.find((item) => item.name === name)
    if (row === undefined) {
      plan.skipped.push(name)
      return
    }
    const value = draftOf(row.kind, raw)
    const current = values[name]
    // Un documento se compara por contenido: el borrador puede llevar otro sangrado.
    const plain = row.kind === 'document' ? objectOf(current) : current
    if (isPristine(row.kind, value, plain)) return
    const edited = !isPristine(row.kind, draftOf(row.kind, plain), document.initial[name])
    plan.changes.push({ name, row, value, ...(guides ?? { roles: [], lost: edited ? [name] : [] }) })
  }

  const guides = Object.entries(proposal.guias ?? {})
  if (guides.length > 0) {
    const current = objectOf(values.node_prompts)
    if (current === null) {
      // Pisar un JSON a medio escribir borraría lo que alguien está editando.
      plan.skipped.push('node_prompts')
    } else {
      const seed = objectOf(document.factory?.node_prompts) ?? {}
      const published = objectOf(document.initial.node_prompts) ?? {}
      const next: Prompts = { ...current }
      // Lo que la propuesta no nombra se queda como está en el borrador.
      for (const [role, body] of guides) next[role] = { ...(current[role] ?? seed[role] ?? {}), ...body }
      const replaced = (role: string, body: Record<string, string>) =>
        Object.keys(body).filter((field) => current[role]?.[field] !== body[field])
      const touched = guides.filter(([role, body]) => replaced(role, body).length > 0)
      put('node_prompts', next, {
        roles: touched.map(([role]) => role),
        lost: touched
          .filter(([role, body]) =>
            replaced(role, body).some((field) => (current[role]?.[field] ?? '') !== (published[role]?.[field] ?? '')),
          )
          .map(([role]) => role),
      })
    }
  }
  for (const [role, model] of Object.entries(proposal.modelos ?? {})) put(`llm_model_${role}`, model)
  for (const [name, value] of Object.entries(proposal.diales ?? {})) put(name, value)
  return plan
}
