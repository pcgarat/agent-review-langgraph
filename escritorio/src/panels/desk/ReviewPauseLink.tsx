import { useRef } from 'react'
import { Button } from 'antd'
import type { DockviewApi } from 'dockview-react'

import { humanPauses, type BandejaView } from '@/panels/desk/bandeja'
import { getBandejaSnapshot, loadBandeja } from '@/panels/desk/bandejaStore'
import { openDecision, selectDecision } from '@/panels/desk/decisionSelection'
import { useReviewSession } from '@/panels/desk/reviewSession'

interface PauseHint {
  kind?: string | null
  pause_kind?: string | null
  pauseId?: string
  pause_id?: string
}

export interface ReviewPauseDetail {
  review_key?: string
  trace?: { pause_kind?: string | null } | null
  paused?: PauseHint | null
}

export interface ReviewPauseLinkProps {
  reviewKey?: string
  /** `true` o `{ kind: 'human' }` enseña el salto. `false` o `kind: 'fix'`, no. */
  humanPause?: boolean | PauseHint | null
  detail?: ReviewPauseDetail | null
  /** El dock, si quien monta el salto ya lo tiene. Si no, se lee del panel padre. */
  api?: DockviewApi
}

export function ReviewPauseLink({ reviewKey, humanPause, detail, api }: ReviewPauseLinkProps = {}) {
  const session = useReviewSession()
  const key = reviewKey !== undefined ? reviewKey : session?.reviewKey
  const body = detail !== undefined ? detail : detailOf(session?.detail)
  return <PauseLink reviewKey={key} humanPause={humanPause} detail={body} api={api} />
}

function PauseLink({ reviewKey, humanPause, detail, api }: ReviewPauseLinkProps) {
  const opening = useRef(false)
  const key = nonempty(reviewKey) ?? nonempty(detail?.review_key)
  const show = key !== undefined && isHumanPause(humanPause, detail)

  if (!show || key === undefined) return null

  const open = (node: HTMLElement) => {
    if (opening.current) return
    opening.current = true
    void resolvePauseId(key, humanPause, detail)
      .then((pauseId) => {
        if (pauseId === null) return
        const selection = { reviewKey: key, pauseId }
        const dock = api ?? dockApiFrom(node)
        if (dock) openDecision(dock, selection)
        else selectDecision(selection)
      })
      .finally(() => {
        opening.current = false
      })
  }

  return (
    <div style={{ flex: '0 0 auto', padding: '0 12px 8px' }}>
      <Button
        type="link"
        size="small"
        htmlType="button"
        style={{ paddingInline: 0 }}
        onClick={(event) => {
          if (event.currentTarget instanceof HTMLElement) open(event.currentTarget)
        }}
      >
        Hay una decisión esperando
      </Button>
    </div>
  )
}

function detailOf(value: unknown): ReviewPauseDetail | null | undefined {
  if (value === null) return null
  if (value === undefined || typeof value !== 'object') return undefined
  return value as ReviewPauseDetail
}

function nonempty(value: unknown): string | undefined {
  return typeof value === 'string' && value !== '' ? value : undefined
}

/** Pausa humana: la traza dice `human`, o el detalle trae una pausa `kind: human`. Una de fix no. */
function isHumanPause(
  humanPause: ReviewPauseLinkProps['humanPause'],
  detail: ReviewPauseDetail | null | undefined,
): boolean {
  if (humanPause === true) return true
  if (humanPause === false || humanPause === null) return false
  if (humanPause !== undefined) return hintIsHuman(humanPause)
  return detailIsHuman(detail)
}

function hintIsHuman(hint: PauseHint): boolean {
  const kind = hint.kind ?? hint.pause_kind ?? null
  if (kind === 'fix') return false
  return kind === 'human'
}

function detailIsHuman(detail: ReviewPauseDetail | null | undefined): boolean {
  if (detail == null) return false
  const pauseKind = detail.trace?.pause_kind ?? null
  const kind = detail.paused?.kind ?? detail.paused?.pause_kind ?? null
  if (pauseKind === 'fix' || kind === 'fix') return false
  return pauseKind === 'human' || kind === 'human'
}

function hintPauseId(humanPause: ReviewPauseLinkProps['humanPause'], detail: ReviewPauseDetail | null | undefined): string | null {
  const fromHint = humanPause !== null && typeof humanPause === 'object' ? idOf(humanPause) : null
  if (fromHint !== null) return fromHint
  return detail?.paused != null ? idOf(detail.paused) : null
}

function idOf(hint: PauseHint): string | null {
  return nonempty(hint.pauseId) ?? nonempty(hint.pause_id) ?? null
}

async function resolvePauseId(
  reviewKey: string,
  humanPause: ReviewPauseLinkProps['humanPause'],
  detail: ReviewPauseDetail | null | undefined,
): Promise<string | null> {
  const hinted = hintPauseId(humanPause, detail)
  if (hinted !== null) return hinted
  const cached = pauseIdIn(getBandejaSnapshot().view, reviewKey)
  if (cached !== null) return cached
  await loadBandeja()
  return pauseIdIn(getBandejaSnapshot().view, reviewKey)
}

function pauseIdIn(view: BandejaView | null, reviewKey: string): string | null {
  if (view === null) return null
  return humanPauses(view.items).find((item) => item.review_key === reviewKey)?.pause_id ?? null
}

interface FiberNode {
  return: FiberNode | null
  memoizedProps?: { containerApi?: unknown } | null
}

/** La ficha no recibe el dock por props: `containerApi` está en el panel que la monta. */
function dockApiFrom(node: HTMLElement): DockviewApi | null {
  const key = Object.getOwnPropertyNames(node).find((name) => name.startsWith('__reactFiber$'))
  let fiber: FiberNode | null =
    key === undefined ? null : ((node as unknown as Record<string, FiberNode | undefined>)[key] ?? null)
  const seen = new Set<FiberNode>()
  while (fiber !== null && !seen.has(fiber)) {
    seen.add(fiber)
    const dock = fiber.memoizedProps?.containerApi
    if (isDockApi(dock)) return dock
    fiber = fiber.return
  }
  return null
}

function isDockApi(value: unknown): value is DockviewApi {
  if (value === null || typeof value !== 'object') return false
  const api = value as { getPanel?: unknown; addPanel?: unknown; hasMaximizedGroup?: unknown }
  return (
    typeof api.getPanel === 'function' &&
    typeof api.addPanel === 'function' &&
    typeof api.hasMaximizedGroup === 'function'
  )
}
