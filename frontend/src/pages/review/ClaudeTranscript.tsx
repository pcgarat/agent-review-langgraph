import { memo, useState, type CSSProperties, type ReactNode } from 'react'
import Markdown, { type Components } from 'react-markdown'
import remarkGfm from 'remark-gfm'

import {
  childBlocks,
  diffLineKind,
  finalAnswer,
  footer,
  isDiff,
  listed,
  prettyJson,
  readLines,
  rootBlocks,
  toolHeadline,
  type Block,
  type NumberedLine,
  type ToolBlock,
  type Transcript,
} from './claudeTranscript'

interface TranscriptProps {
  transcript: Transcript
  /** El SSE mandó `end`: lo que siga en curso pasa a «sin resultado» (TC9). */
  ended: boolean
}

/**
 * La transcripción del CLI como la enseña Claude Code (033): prosa a la vista y
 * un titular cerrado por herramienta, subagente y pensamiento.
 *
 * Todo es texto de terceros (P13). La prosa pasa por `react-markdown` sin HTML
 * crudo ni imágenes; el cuerpo de una herramienta no pasa por el markdown.
 */
export function ClaudeTranscript({ transcript, ended }: TranscriptProps) {
  const answer = finalAnswer(transcript)
  const end = footer(transcript, ended)
  return (
    <>
      {rootBlocks(transcript, ended).map((block) => (
        <BlockView key={block.key} block={block} transcript={transcript} ended={ended} />
      ))}
      {answer === null ? null : <TextView text={answer} />}
      {end === null ? null : (
        <p className={`claude-footer claude-footer--${end.tone}`}>{end.text}</p>
      )}
    </>
  )
}

interface BlockProps {
  block: Block
  transcript: Transcript
  ended: boolean
}

/**
 * Un bloque solo se vuelve a pintar si cambió. Un `Agent` depende también de sus
 * hijos, que viven en el estado y no en el bloque.
 */
const BlockView = memo(
  function BlockView({ block, transcript, ended }: BlockProps) {
    switch (block.kind) {
      case 'prose':
        return <Prose text={block.text} />
      case 'json':
        return <JsonFold text={block.pretty} />
      case 'thinking':
        return (
          <Fold className="claude-thinking" summary="Pensando">
            {() => <pre className="claude-code">{block.text}</pre>}
          </Fold>
        )
      case 'notice':
        return <NoticeView lines={block.lines} />
      case 'tool':
        return <ToolView tool={block} transcript={transcript} ended={ended} />
    }
  },
  (prev, next) =>
    prev.block === next.block &&
    prev.ended === next.ended &&
    prev.transcript.cwd === next.transcript.cwd &&
    (!next.transcript.children.has(next.block.key) || prev.transcript === next.transcript),
)

/**
 * Un `<details>` sin `open` (TC2). El cuerpo no se pinta hasta abrirlo: un fichero
 * de miles de líneas no pesa en la ficha mientras nadie lo mira (R3).
 */
function Fold({
  className,
  summary,
  children,
}: {
  className?: string
  summary: ReactNode
  children: () => ReactNode
}) {
  const [open, setOpen] = useState(false)
  return (
    <details
      className={`claude-fold ${className ?? ''}`}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>{summary}</summary>
      {open ? <div className="claude-fold-body">{children()}</div> : null}
    </details>
  )
}

function ToolView({ tool, transcript, ended }: { tool: ToolBlock; transcript: Transcript; ended: boolean }) {
  const { verb, arg, notes, tone } = toolHeadline(tool, transcript.cwd, ended)
  const summary = (
    <>
      <span className="claude-verb">{verb}</span>
      {arg === '' ? null : (
        <>
          {' '}
          <span className="claude-arg">{arg}</span>
        </>
      )}
      {notes.map((note) => (
        <span key={note} className="claude-note">
          {' · '}
          {note}
        </span>
      ))}
    </>
  )
  return (
    <Fold className={`claude-tool claude-tone-${tone}`} summary={summary}>
      {() => <ToolBody tool={tool} transcript={transcript} ended={ended} />}
    </Fold>
  )
}

function ToolBody({ tool, transcript, ended }: { tool: ToolBlock; transcript: Transcript; ended: boolean }) {
  const children = childBlocks(transcript, tool.key)
  const body = tool.body
  return (
    <>
      {children.map((block) => (
        <BlockView key={block.key} block={block} transcript={transcript} ended={ended} />
      ))}
      {body === null || body === '' ? null : <ResultView tool={tool} body={body} />}
    </>
  )
}

function ResultView({ tool, body }: { tool: ToolBlock; body: string }) {
  if (tool.status === 'error') return <pre className="claude-code">{body}</pre>
  switch (tool.name) {
    case 'Read':
      return <GutterView lines={readLines(body)} />
    case 'Grep':
    case 'Glob':
      return <pre className="claude-code">{listed(body).join('\n')}</pre>
    case 'Agent':
      return <pre className="claude-code claude-report">{body}</pre>
    default:
      return isDiff(body) ? <DiffView text={body} /> : <pre className="claude-code claude-terminal">{body}</pre>
  }
}

function GutterView({ lines, lang }: { lines: NumberedLine[]; lang?: string }) {
  const width = Math.max(1, ...lines.map((line) => line.number.length))
  return (
    <pre className="claude-code claude-gutter" style={{ '--gutter': `${width}ch` } as CSSProperties}>
      {lang ? <span className="claude-lang">{lang}</span> : null}
      {lines.map((line, index) => (
        <span key={index} className="claude-line">
          <span className="claude-line-number" aria-hidden="true">
            {line.number}
          </span>
          {line.text}
          {'\n'}
        </span>
      ))}
    </pre>
  )
}

function DiffView({ text }: { text: string }) {
  return (
    <pre className="claude-code claude-diff">
      {text.split('\n').map((line, index) => (
        <span key={index} className={`claude-line claude-diff-${diffLineKind(line)}`}>
          {line}
          {'\n'}
        </span>
      ))}
    </pre>
  )
}

function JsonFold({ text }: { text: string }) {
  return (
    <Fold className="claude-json" summary="Respuesta final (JSON)">
      {() => <pre className="claude-code">{text}</pre>}
    </Fold>
  )
}

function NoticeView({ lines }: { lines: readonly string[] }) {
  const [only] = lines
  if (lines.length === 1 && only !== undefined && !only.includes('\n')) {
    return <p className="claude-notice">{only}</p>
  }
  return (
    <Fold className="claude-notice" summary={`Aviso del proceso · ${lines.length} líneas`}>
      {() => <pre className="claude-code">{lines.join('\n')}</pre>}
    </Fold>
  )
}

function TextView({ text }: { text: string }) {
  const pretty = prettyJson(text)
  return pretty === null ? <Prose text={text} /> : <JsonFold text={pretty} />
}

/** Lo mínimo del árbol hast que hace falta para leer una valla. */
interface HastNode {
  type: string
  tagName?: string
  value?: string
  properties?: { className?: unknown }
  children?: HastNode[]
}

function hastText(node: HastNode): string {
  if (node.type === 'text') return node.value ?? ''
  return (node.children ?? []).map(hastText).join('')
}

/** Una valla de la prosa usa la vista de código, no la del markdown (§5.3). */
const MARKDOWN_COMPONENTS: Components = {
  pre({ node }) {
    const code = (node as HastNode | undefined)?.children?.find((child) => child.tagName === 'code')
    if (code === undefined) return null
    const classes = Array.isArray(code.properties?.className) ? code.properties.className : []
    const lang = classes
      .map(String)
      .find((name) => name.startsWith('language-'))
      ?.slice('language-'.length)
    const text = hastText(code).replace(/\n$/, '')
    if (lang === 'diff' || isDiff(text)) return <DiffView text={text} />
    return (
      <GutterView
        lang={lang}
        lines={text.split('\n').map((line, index) => ({ number: String(index + 1), text: line }))}
      />
    )
  },
}

/**
 * Prosa del asistente. Sin `rehype-raw`: el HTML embebido se ve como texto. Sin
 * imágenes: una imagen remota es una petición que decide el texto (TC6).
 */
function Prose({ text }: { text: string }) {
  return (
    <div className="claude-prose">
      <Markdown remarkPlugins={[remarkGfm]} disallowedElements={['img']} components={MARKDOWN_COMPONENTS}>
        {text}
      </Markdown>
    </div>
  )
}
