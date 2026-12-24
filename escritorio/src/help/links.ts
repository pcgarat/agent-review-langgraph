/**
 * Enlaces y anclas de la ayuda (084). Un enlace interno va sin `.md`:
 * `glosario#recall` (misma sección) o `../inicio/index` (otra). El ancla de un
 * encabezado normal es su texto en minúsculas, sin tildes y con guiones; la de
 * un término del glosario, el `{#id}` del encabezado.
 */

import type { HelpTarget } from '@/help/helpApi'

const TERM_SUFFIX = /\s*\{#([a-z0-9-]+)\}\s*$/

/** Separa `Recall {#recall}` en el texto visible y el id. */
export function splitTermId(text: string): { text: string; id: string | null } {
  const match = TERM_SUFFIX.exec(text)
  if (match === null) return { text, id: null }
  return { text: text.slice(0, match.index), id: match[1] ?? null }
}

export function slugify(text: string): string {
  return text
    .replace(TERM_SUFFIX, '')
    .replace(/\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/[`*_]/g, '')
    .normalize('NFD')
    .replace(/\p{Mn}/gu, '')
    .toLowerCase()
    .replace(/[^a-z0-9\s-]/g, '')
    .trim()
    .replace(/[\s-]+/g, '-')
}

/** Ancla de un encabezado: el `{#id}` si lo tiene; si no, el slug del texto. */
export function headingAnchor(text: string): string {
  const { id } = splitTermId(text)
  return id ?? slugify(text)
}

/** Id del elemento en el DOM: con prefijo, para no chocar con otros del escritorio. */
export function domId(anchor: string): string {
  return `ayuda-${anchor}`
}

export function isExternal(href: string): boolean {
  return /^[a-z][a-z0-9+.-]*:/i.test(href)
}

/** Resuelve un enlace interno desde la sección actual. `null` si es externo o no se entiende. */
export function resolveLink(href: string, section: string): HelpTarget | null {
  if (isExternal(href)) return null
  const [path = '', anchor] = href.split('#', 2)
  if (path === '') return anchor ? { section, slug: '', anchor } : null
  const parts = path.replace(/\.md$/, '').split('/').filter((part) => part !== '' && part !== '.')
  const [first = '', second = '', third = ''] = parts
  let target: HelpTarget | null = null
  if (parts.length === 1) target = { section, slug: first }
  else if (parts.length === 3 && first === '..') target = { section: second, slug: third }
  if (target === null) return null
  return anchor ? { ...target, anchor } : target
}
