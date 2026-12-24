import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Alert, Breadcrumb, Button, Flex, Menu, Select, Skeleton, Tooltip, Typography } from 'antd'
import { ArrowLeftOutlined, ArrowRightOutlined, MenuOutlined } from '@ant-design/icons'
import type { IDockviewPanelProps } from 'dockview-react'

import { ApiError } from '@/api/client'
import {
  HOME,
  findPage,
  loadHelpIndex,
  loadHelpPage,
  type HelpIndex,
  type HelpKind,
  type HelpPage,
  type HelpPageSummary,
  type HelpTarget,
} from '@/help/helpApi'
import { domId, headingAnchor, splitTermId } from '@/help/links'
import type { PanelParams } from '@/workspace/registry'

const HelpMarkdown = lazy(() => import('@/help/HelpMarkdown'))

const KIND_GROUPS: { kind: HelpKind; label: string }[] = [
  { kind: 'indice', label: 'Inicio' },
  { kind: 'glosario', label: 'Glosario' },
  { kind: 'pantalla', label: 'Pantallas' },
  { kind: 'guia', label: 'Guías paso a paso' },
]

const FENCE = /^\s*(```|~~~)/

function plain(text: string): string {
  return splitTermId(text).text.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1').replace(/[`*_]/g, '')
}

/** Encabezados `##` de la página, para «En esta página». */
export function pageOutline(markdown: string): { anchor: string; text: string }[] {
  const out: { anchor: string; text: string }[] = []
  let fence = false
  for (const line of markdown.split('\n')) {
    if (FENCE.test(line)) fence = !fence
    if (fence) continue
    const match = /^##\s+(.+?)\s*$/.exec(line)
    if (match?.[1]) out.push({ anchor: headingAnchor(match[1]), text: plain(match[1]) })
  }
  return out
}

/** Términos `{#id}` del glosario en orden alfabético, para su índice. */
export function glossaryIndex(markdown: string): { anchor: string; text: string }[] {
  const out: { anchor: string; text: string }[] = []
  let fence = false
  for (const line of markdown.split('\n')) {
    if (FENCE.test(line)) fence = !fence
    if (fence) continue
    const match = /^#{2,6}\s+(.+?\{#[a-z0-9-]+\})\s*$/.exec(line)
    if (match?.[1]) out.push({ anchor: headingAnchor(match[1]), text: plain(match[1]) })
  }
  return out.sort((a, b) => a.text.localeCompare(b.text, 'es'))
}

/** En el menú, el grupo ya dice «Pantallas» o «Guías»: sobra el prefijo del título. */
export function menuLabel(title: string): string {
  const short = title.replace(/^(Pantalla|Guía):\s*/, '')
  return short.charAt(0).toUpperCase() + short.slice(1)
}

function sameTarget(a: HelpTarget, b: HelpTarget): boolean {
  return a.section === b.section && a.slug === b.slug && a.anchor === b.anchor
}

interface History {
  entries: HelpTarget[]
  position: number
}

/** El panel de la ayuda (084): índice de la sección a la izquierda y la página a la derecha. */
export function HelpPanel({ params }: IDockviewPanelProps<PanelParams>) {
  const requested = params.panel === 'help' ? params.target : HOME
  const nonce = params.panel === 'help' ? params.nonce : 0
  const [index, setIndex] = useState<HelpIndex | null>(null)
  const [indexError, setIndexError] = useState<string | null>(null)
  const [history, setHistory] = useState<History>({ entries: [requested], position: 0 })
  const [page, setPage] = useState<HelpPage | null>(null)
  const [pageError, setPageError] = useState<string | null>(null)
  const [showNav, setShowNav] = useState(true)
  // El markdown que HelpMarkdown ya tiene en el DOM: llega tarde la primera vez,
  // porque HelpMarkdown es perezoso y su chunk se baja después de la página.
  const [renderedMarkdown, setRenderedMarkdown] = useState<string | null>(null)
  // Cada petición de navegar baja al ancla, aunque sea la misma que se ve.
  const [scrollTick, setScrollTick] = useState(0)
  const scroller = useRef<HTMLDivElement>(null)

  const current = history.entries[history.position] ?? HOME

  useEffect(() => {
    let live = true
    loadHelpIndex()
      .then((value) => {
        if (live) setIndex(value)
      })
      .catch((caught: unknown) => {
        if (live) setIndexError(caught instanceof Error ? caught.message : 'No se pudo leer la ayuda')
      })
    return () => {
      live = false
    }
  }, [])

  const navigate = useCallback((target: HelpTarget) => {
    setScrollTick((tick) => tick + 1)
    setHistory((prev) => {
      const here = prev.entries[prev.position] ?? HOME
      const next = target.slug === '' ? { ...here, anchor: target.anchor, notice: undefined } : target
      if (sameTarget(here, next) && here.notice === next.notice) return prev
      const entries = [...prev.entries.slice(0, prev.position + 1), next]
      return { entries, position: entries.length - 1 }
    })
  }, [])

  // El botón de ayuda o un tooltip piden otra página: entra en el historial.
  const lastNonce = useRef(nonce)
  useEffect(() => {
    if (lastNonce.current === nonce) return
    lastNonce.current = nonce
    navigate(requested)
  }, [nonce, requested, navigate])

  useEffect(() => {
    let live = true
    if (page !== null && page.section === current.section && page.slug === current.slug) return
    setPageError(null)
    loadHelpPage(current.section, current.slug)
      .then((value) => {
        if (live) setPage(value)
      })
      .catch((caught: unknown) => {
        if (!live) return
        setPage(null)
        setPageError(
          caught instanceof ApiError && caught.status === 404
            ? 'Esa página de la ayuda no existe.'
            : caught instanceof Error
              ? caught.message
              : 'No se pudo leer la página',
        )
      })
    return () => {
      live = false
    }
    // `page` no entra: solo importa si la página pedida ya es la que se ve.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [current.section, current.slug])

  const shown = page !== null && page.section === current.section && page.slug === current.slug ? page : null

  // Al cambiar de página o de ancla, o al pedirla otra vez, se baja al ancla o se
  // vuelve arriba. Solo con la página ya pintada: antes, el ancla aún no existe.
  useEffect(() => {
    if (shown === null || renderedMarkdown !== shown.markdown) return
    const frame = window.requestAnimationFrame(() => {
      const box = scroller.current
      if (box === null) return
      const anchor = current.anchor
      const element = anchor ? box.querySelector<HTMLElement>(`#${CSS.escape(domId(anchor))}`) : null
      if (element === null) {
        box.scrollTop = 0
        return
      }
      element.scrollIntoView?.({ block: 'start' })
      element.classList.add('help-md__target')
      window.setTimeout(() => element.classList.remove('help-md__target'), 1600)
    })
    return () => window.cancelAnimationFrame(frame)
  }, [shown, renderedMarkdown, current.anchor, history.position, scrollTick])

  const section = index?.sections.find((item) => item.id === current.section)

  const siblings = useMemo(() => {
    if (section === undefined || shown === null) return { prev: undefined, next: undefined }
    const group = section.pages.filter((item) => item.kind === shown.kind)
    const at = group.findIndex((item) => item.slug === shown.slug)
    return { prev: at > 0 ? group[at - 1] : undefined, next: at >= 0 ? group[at + 1] : undefined }
  }, [section, shown])

  if (indexError !== null) {
    return (
      <div className="panel-scroll">
        <Alert type="warning" showIcon title="La ayuda necesita el servidor." description={indexError} />
      </div>
    )
  }
  if (index === null) {
    return (
      <div className="panel-scroll">
        <Skeleton active paragraph={{ rows: 6 }} />
      </div>
    )
  }

  const go = (slug: string) => navigate({ section: current.section, slug })
  const outline = shown ? pageOutline(shown.markdown) : []
  const terms = shown?.kind === 'glosario' ? glossaryIndex(shown.markdown) : []
  const home = findPage(index, HOME.section, HOME.slug)

  return (
    <div className={`help-panel${showNav ? '' : ' help-panel--wide'}`}>
      {showNav ? (
        <aside className="help-panel__nav" aria-label="Índice de la ayuda">
          <Select
            aria-label="Sección de la ayuda"
            size="small"
            value={current.section}
            onChange={(value: string) => navigate({ section: value, slug: 'index' })}
            options={index.sections.map((item) => ({ value: item.id, label: item.title }))}
            style={{ width: '100%' }}
          />
          <Menu
            mode="inline"
            inlineIndent={12}
            selectedKeys={[current.slug]}
            onClick={({ key }) => go(String(key))}
            items={KIND_GROUPS.flatMap(({ kind, label }) => {
              const pages = (section?.pages ?? []).filter((item) => item.kind === kind)
              if (pages.length === 0) return []
              return [
                {
                  type: 'group' as const,
                  key: `grupo-${kind}`,
                  label,
                  children: pages.map((item: HelpPageSummary) => ({
                    key: item.slug,
                    label: <span title={item.title}>{menuLabel(item.title)}</span>,
                  })),
                },
              ]
            })}
          />
        </aside>
      ) : null}
      <div className="help-panel__page panel-scroll" ref={scroller}>
        <Flex gap={4} align="center" className="help-panel__bar">
          <Tooltip title={showNav ? 'Ocultar el índice' : 'Ver el índice'}>
            <Button
              size="small"
              type="text"
              icon={<MenuOutlined />}
              aria-label={showNav ? 'Ocultar el índice' : 'Ver el índice'}
              aria-pressed={showNav}
              onClick={() => setShowNav((value) => !value)}
            />
          </Tooltip>
          <Button
            size="small"
            type="text"
            icon={<ArrowLeftOutlined />}
            aria-label="Atrás"
            disabled={history.position === 0}
            onClick={() => setHistory((prev) => ({ ...prev, position: Math.max(0, prev.position - 1) }))}
          />
          <Button
            size="small"
            type="text"
            icon={<ArrowRightOutlined />}
            aria-label="Adelante"
            disabled={history.position >= history.entries.length - 1}
            onClick={() =>
              setHistory((prev) => ({ ...prev, position: Math.min(prev.entries.length - 1, prev.position + 1) }))
            }
          />
          <Breadcrumb
            items={[
              { title: <a onClick={() => navigate(HOME)}>{home?.title ?? 'Ayuda'}</a> },
              ...(section !== undefined && section.id !== HOME.section
                ? [{ title: <a onClick={() => go('index')}>{section.title}</a> }]
                : []),
              ...(shown !== null && shown.slug !== 'index' ? [{ title: shown.title }] : []),
            ]}
          />
        </Flex>
        {current.notice ? <Alert type="info" showIcon title={current.notice} className="help-panel__notice" /> : null}
        {pageError !== null ? (
          <Alert
            type="error"
            showIcon
            title={pageError}
            action={
              <Button size="small" onClick={() => navigate(HOME)}>
                Ir al inicio
              </Button>
            }
          />
        ) : null}
        {shown === null && pageError === null ? <Skeleton active paragraph={{ rows: 8 }} /> : null}
        {shown !== null ? (
          <article className="help-page">
            <Typography.Title level={3} className="help-page__title">
              {shown.title}
            </Typography.Title>
            {shown.summary ? <Typography.Paragraph type="secondary">{shown.summary}</Typography.Paragraph> : null}
            {outline.length >= 3 && shown.kind !== 'glosario' ? (
              <nav className="help-page__toc" aria-label="En esta página">
                <Typography.Text strong>En esta página</Typography.Text>
                <ul>
                  {outline.map((item) => (
                    <li key={item.anchor}>
                      <a onClick={() => navigate({ section: current.section, slug: '', anchor: item.anchor })}>
                        {item.text}
                      </a>
                    </li>
                  ))}
                </ul>
              </nav>
            ) : null}
            {terms.length > 0 ? (
              <nav className="help-page__terms" aria-label="Términos del glosario">
                {terms.map((item) => (
                  <a
                    key={item.anchor}
                    onClick={() => navigate({ section: current.section, slug: '', anchor: item.anchor })}
                  >
                    {item.text}
                  </a>
                ))}
              </nav>
            ) : null}
            <Suspense fallback={<Skeleton active paragraph={{ rows: 8 }} />}>
              <HelpMarkdown markdown={shown.markdown} section={shown.section} onNavigate={navigate} onRendered={setRenderedMarkdown} />
            </Suspense>
            {siblings.prev || siblings.next ? (
              <Flex justify="space-between" gap={12} className="help-page__pager">
                {siblings.prev ? (
                  <Button onClick={() => go(siblings.prev!.slug)} icon={<ArrowLeftOutlined />}>
                    {siblings.prev.title}
                  </Button>
                ) : (
                  <span />
                )}
                {siblings.next ? (
                  <Button onClick={() => go(siblings.next!.slug)} icon={<ArrowRightOutlined />} iconPlacement="end">
                    {siblings.next.title}
                  </Button>
                ) : null}
              </Flex>
            ) : null}
          </article>
        ) : null}
      </div>
    </div>
  )
}
