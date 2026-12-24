/**
 * La ayuda del escritorio (084): el índice, las páginas y los términos del
 * glosario, servidos por `/api/help`. El índice y los términos se piden una vez
 * por sesión del navegador: no cambian mientras el escritorio está abierto.
 */

import { useEffect, useState } from 'react'

import { api } from '@/api/client'

export type HelpKind = 'indice' | 'glosario' | 'pantalla' | 'guia'

export interface HelpPageSummary {
  slug: string
  title: string
  kind: HelpKind
  order: number
  summary: string
  panel: string
}

export interface HelpSection {
  id: string
  title: string
  pages: HelpPageSummary[]
}

export interface HelpIndex {
  sections: HelpSection[]
}

export interface HelpPage extends HelpPageSummary {
  section: string
  markdown: string
}

export interface HelpTerm {
  title: string
  short: string
}

/** Dónde abrir la ayuda: sección, página y, si hace falta, el ancla. */
export interface HelpTarget {
  section: string
  slug: string
  anchor?: string
  /** Aviso arriba de la página, p. ej. «Reviews aún no tiene ayuda». */
  notice?: string
}

export const HOME: HelpTarget = { section: 'inicio', slug: 'index' }

let indexPromise: Promise<HelpIndex> | null = null
const termsPromises = new Map<string, Promise<Record<string, HelpTerm>>>()

export function loadHelpIndex(): Promise<HelpIndex> {
  // `Promise.resolve().then` también recoge un fallo síncrono del cliente.
  indexPromise ??= Promise.resolve()
    .then(() => api.get<HelpIndex>('/api/help'))
    .then((body) => ({ sections: Array.isArray(body?.sections) ? body.sections : [] }))
    .catch((caught: unknown) => {
      indexPromise = null
      throw caught
    })
  return indexPromise
}

export function loadHelpPage(section: string, slug: string): Promise<HelpPage> {
  return api.get<HelpPage>(`/api/help/${encodeURIComponent(section)}/${encodeURIComponent(slug)}`)
}

export function loadHelpTerms(section: string): Promise<Record<string, HelpTerm>> {
  let pending = termsPromises.get(section)
  if (pending === undefined) {
    pending = Promise.resolve()
      .then(() =>
        api.get<{ terms?: Record<string, HelpTerm> }>(`/api/help/${encodeURIComponent(section)}/terminos`),
      )
      .then((body) => body?.terms ?? {})
      .catch((caught: unknown) => {
        termsPromises.delete(section)
        throw caught
      })
    termsPromises.set(section, pending)
  }
  return pending
}

/** Solo para los tests: olvida lo pedido. */
export function resetHelpCache(): void {
  indexPromise = null
  termsPromises.clear()
}

/** Los términos de una sección, o `null` mientras llegan o si no hay servidor. */
export function useHelpTerms(section: string): Record<string, HelpTerm> | null {
  const [terms, setTerms] = useState<Record<string, HelpTerm> | null>(null)
  useEffect(() => {
    let live = true
    loadHelpTerms(section)
      .then((value) => {
        if (live) setTerms(value)
      })
      .catch(() => {
        if (live) setTerms(null)
      })
    return () => {
      live = false
    }
  }, [section])
  return terms
}

export function findPage(index: HelpIndex, section: string, slug: string): HelpPageSummary | undefined {
  return index.sections.find((item) => item.id === section)?.pages.find((page) => page.slug === slug)
}
