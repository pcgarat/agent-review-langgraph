import { useEffect, useMemo, type ReactNode } from 'react'
import { Alert, Typography } from 'antd'
import Markdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'

import type { HelpTarget } from '@/help/helpApi'
import { domId, headingAnchor, isExternal, resolveLink, splitTermId } from '@/help/links'

/** Nodo de mdast, lo justo para el plugin: no depende de los tipos de unified. */
interface MdNode {
  type: string
  value?: string
  depth?: number
  children?: MdNode[]
  data?: { hProperties?: Record<string, string> }
}

const CALLOUT = /^\[!(TIP|NOTE|WARNING|TECH)\][ \t]*\n?/

export const CALLOUTS: Record<string, { type: 'info' | 'success' | 'warning'; label: string }> = {
  TIP: { type: 'success', label: 'Consejo' },
  NOTE: { type: 'info', label: 'Nota' },
  WARNING: { type: 'warning', label: 'Atención' },
  TECH: { type: 'info', label: 'Para profundizar' },
}

function nodeText(node: MdNode): string {
  if (typeof node.value === 'string') return node.value
  return (node.children ?? []).map(nodeText).join('')
}

/**
 * Anclas de los encabezados (con el `{#id}` del glosario fuera del texto) y
 * avisos `> [!TIP]`, `> [!NOTE]`, `> [!WARNING]` y `> [!TECH]`.
 */
function remarkHelp() {
  return (tree: MdNode) => {
    const walk = (node: MdNode) => {
      if (node.type === 'heading') {
        const anchor = headingAnchor(nodeText(node))
        const last = node.children?.[node.children.length - 1]
        if (last?.type === 'text' && typeof last.value === 'string') {
          last.value = splitTermId(last.value).text
        }
        node.data = { ...node.data, hProperties: { id: domId(anchor) } }
      }
      if (node.type === 'blockquote') {
        const first = node.children?.[0]
        const text = first?.type === 'paragraph' ? first.children?.[0] : undefined
        const match = text?.type === 'text' && typeof text.value === 'string' ? CALLOUT.exec(text.value) : null
        if (match !== null && text !== undefined && first !== undefined) {
          text.value = (text.value ?? '').slice(match[0].length)
          if (text.value === '' && first.children !== undefined) {
            first.children = first.children.slice(1)
            if (first.children[0]?.type === 'break') first.children = first.children.slice(1)
          }
          if (first.children?.length === 0) node.children = node.children?.slice(1)
          node.data = { ...node.data, hProperties: { 'data-callout': match[1] ?? '' } }
        }
      }
      node.children?.forEach(walk)
    }
    walk(tree)
  }
}

/** Tablas y código con el estilo de la ayuda. Los usa también el informe del analista. */
export const MARKDOWN_BLOCKS: Components = {
  table: ({ children }) => (
    <div className="help-md__table">
      <table>{children}</table>
    </div>
  ),
  hr: () => <hr className="help-md__rule" />,
  pre: ({ children }) => <pre className="help-md__pre">{children}</pre>,
  code: ({ className, children }) => {
    // Un bloque (dentro de `pre`) trae lenguaje o saltos de línea; el inline, no.
    const block = (className ?? '').includes('language-') || String(children).includes('\n')
    if (block) return <code className={className}>{children}</code>
    return <Typography.Text code>{children}</Typography.Text>
  },
}

interface HelpMarkdownProps {
  markdown: string
  section: string
  onNavigate: (target: HelpTarget) => void
  /** Avisa cuando `markdown` ya está en el DOM: el panel baja al ancla entonces. */
  onRendered?: (markdown: string) => void
}

/** Una página de la ayuda pintada con antd: sigue el tema y no inyecta HTML. */
export default function HelpMarkdown({ markdown, section, onNavigate, onRendered }: HelpMarkdownProps) {
  useEffect(() => {
    onRendered?.(markdown)
  }, [markdown, onRendered])
  const components = useMemo<Components>(
    () => ({
      a: ({ href = '', children }) => {
        if (isExternal(href)) {
          return (
            <a href={href} target="_blank" rel="noreferrer">
              {children}
            </a>
          )
        }
        const target = resolveLink(href, section)
        return (
          <a
            href={`#${href}`}
            onClick={(event) => {
              event.preventDefault()
              if (target !== null) onNavigate(target)
            }}
          >
            {children}
          </a>
        )
      },
      blockquote: ({ node, children, ...props }) => {
        const kind = (props as Record<string, unknown>)['data-callout']
        const callout = typeof kind === 'string' ? CALLOUTS[kind] : undefined
        if (callout === undefined) return <blockquote className="help-md__quote">{children}</blockquote>
        return (
          <Alert
            className={`help-md__callout help-md__callout--${String(kind).toLowerCase()}`}
            type={callout.type}
            showIcon
            title={callout.label}
            description={children as ReactNode}
          />
        )
      },
      ...MARKDOWN_BLOCKS,
    }),
    [section, onNavigate],
  )
  return (
    <div className="help-md">
      <Markdown remarkPlugins={[remarkGfm, remarkHelp]} components={components}>
        {markdown}
      </Markdown>
    </div>
  )
}
