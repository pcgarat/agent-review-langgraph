import { useSyncExternalStore } from 'react'

import type { StackEnv } from '@/api/types'
import type { VcsProvider } from '@/config/catalog'

/**
 * Borrador del proveedor de VCS (053 D1–D4): la elección y el token que aún no
 * están en `data/stack.env`.
 *
 * No es un dial, pero se aplica igual que uno: sale en el panel de cambios y lo
 * escribe «Publicar». Vive fuera del bloque Proveedor para que siga pendiente al
 * cambiar de sección, y fuera del documento de diales porque no va a Postgres.
 */

export const PROVIDER_LABEL: Record<VcsProvider, string> = { twg: 'Bitbucket', github: 'GitHub' }

/** Token que va con cada proveedor (053 D4). */
export const PROVIDER_TOKEN: Record<VcsProvider, string> = {
  twg: 'TWG_BBC_TOKEN',
  github: 'GITHUB_TOKEN',
}

/** El de fábrica: `VCS_PROVIDER` vacío se lee así (`settings.vcs_provider`). */
export const FACTORY_PROVIDER: VcsProvider = 'github'

export interface StackDraftState {
  /** Lo último leído o escrito de `data/stack.env`. */
  env: StackEnv | null
  /** Proveedor elegido y sin publicar; `null` si es el guardado. */
  choice: VcsProvider | null
  /** Token escrito y sin publicar, del proveedor elegido. */
  token: string
}

/** Una fila del panel de cambios. */
export interface StackChange {
  name: string
  label: string
  published: string
  next: string
}

const INITIAL: StackDraftState = { env: null, choice: null, token: '' }

let state: StackDraftState = INITIAL
/** Sube con cada escritura de `env`: una lectura que llega tarde no pisa otra más nueva. */
let envVersion = 0
const listeners = new Set<() => void>()

function set(next: Partial<StackDraftState>): void {
  state = { ...state, ...next }
  for (const listener of listeners) listener()
}

export function getStackDraft(): StackDraftState {
  return state
}

export function subscribeStackDraft(listener: () => void): () => void {
  listeners.add(listener)
  return () => listeners.delete(listener)
}

export function useStackDraft(): StackDraftState {
  return useSyncExternalStore(subscribeStackDraft, getStackDraft)
}

function asProvider(value: string | undefined): VcsProvider | null {
  return value === 'twg' || value === 'github' ? value : null
}

/** Lo guardado en `data/stack.env`. Vacío cuenta como el de fábrica. */
export function savedProvider(env: StackEnv | null): VcsProvider | null {
  if (env === null) return null
  const field = env.fields.find((item) => item.name === 'VCS_PROVIDER')
  if (field === undefined) return null
  return asProvider(field.value?.trim().toLowerCase()) ?? FACTORY_PROVIDER
}

export function stackEnvVersion(): number {
  return envVersion
}

/**
 * Lo leído o escrito de `data/stack.env`. Si cambia el proveedor guardado, el
 * borrador se ajusta: elegir lo que ya está guardado deja de ser un cambio, y un
 * token escrito para otro proveedor se vacía (no se publica con la clave ajena).
 */
export function setStackEnv(env: StackEnv | null): void {
  envVersion += 1
  if (env === null) {
    set({ env })
    return
  }
  const before = state.choice ?? savedProvider(state.env)
  const saved = savedProvider(env)
  const choice = state.choice === saved ? null : state.choice
  const after = choice ?? saved
  set({ env, choice, token: before === null || before === after ? state.token : '' })
}

/** Elegir el guardado deshace la elección. El token escrito era del otro: se vacía. */
export function chooseProvider(provider: VcsProvider): void {
  set({ choice: provider === savedProvider(state.env) ? null : provider, token: '' })
}

export function setProviderToken(token: string): void {
  set({ token })
}

/** Deshace una fila del panel. Deshacer el proveedor deshace también su token. */
export function restoreStack(name: string): void {
  if (name === 'VCS_PROVIDER') set({ choice: null, token: '' })
  else set({ token: '' })
}

export function clearStackDraft(): void {
  set({ choice: null, token: '' })
}

/**
 * Olvida el borrador y lo leído. Lo llama `WorkspaceProvider` al desmontarse
 * (salir) o al cambiar entre el ejemplo y el servidor: un token sin publicar no
 * pasa a la sesión siguiente.
 */
export function resetStackDraft(): void {
  state = INITIAL
  envVersion += 1
  for (const listener of listeners) listener()
}

/** Las filas que enseña el panel de cambios. */
export function stackChanges(draft: StackDraftState): StackChange[] {
  const saved = savedProvider(draft.env)
  if (saved === null) return []
  const changes: StackChange[] = []
  const current = draft.choice ?? saved
  if (current !== saved) {
    changes.push({
      name: 'VCS_PROVIDER',
      label: 'Proveedor',
      published: PROVIDER_LABEL[saved],
      next: PROVIDER_LABEL[current],
    })
  }
  if (draft.token.trim() !== '') {
    const name = PROVIDER_TOKEN[current]
    const field = draft.env?.fields.find((item) => item.name === name)
    changes.push({
      name,
      label: `Token de ${PROVIDER_LABEL[current]}`,
      published: field?.set ? 'Puesto' : 'Vacío',
      next: 'Nuevo',
    })
  }
  return changes
}

/** Lo que se manda a `POST /api/stack/env`. */
export function stackValues(draft: StackDraftState): Record<string, string> {
  const saved = savedProvider(draft.env)
  const values: Record<string, string> = {}
  if (saved === null) return values
  const current = draft.choice ?? saved
  if (current !== saved) values.VCS_PROVIDER = current
  if (draft.token.trim() !== '') values[PROVIDER_TOKEN[current]] = draft.token.trim()
  return values
}
