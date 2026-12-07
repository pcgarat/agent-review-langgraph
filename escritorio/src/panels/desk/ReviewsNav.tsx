import { useCallback, useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { Alert, Button, Dropdown, Skeleton, Typography } from 'antd'
import type { DockviewApi, IDockviewPanelProps } from 'dockview-react'

import { api } from '@/api/client'
import { useWorkspace } from '@/config/workspace'
import { openOrActivate } from '@/workspace/layout'

import {
  REVIEW_VIEWS,
  STATE_PATH,
  STATUS_LABEL,
  VIEW_LABEL,
  engineText,
  filterName,
  filterReviews,
  historyPath,
  reviewLoadError,
  reviewsFromPayloads,
  type ReviewRow,
  type ReviewSnapshot,
  type ReviewView,
} from './reviews'
import { openReviewTab } from './reviewTabs'
import './reviews.css'

const SKELETON_FILTERS = ['f1', 'f2', 'f3', 'f4']
const SKELETON_ROWS = ['r1', 'r2', 'r3', 'r4', 'r5', 'r6']

function useIsExample(): boolean {
  try {
    return useWorkspace().mode === 'example'
  } catch {
    return false
  }
}

const EMPTY_SNAPSHOT: ReviewSnapshot = {
  queue: [],
  active: [],
  human: [],
  fix: [],
  parked: [],
  dead: [],
  done: [],
}

export function ReviewsNav({ containerApi }: IDockviewPanelProps) {
  const example = useIsExample()
  const [snapshot, setSnapshot] = useState<ReviewSnapshot | null>(example ? EMPTY_SNAPSHOT : null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(!example)
  const [busy, setBusy] = useState(false)
  const [view, setView] = useState<ReviewView>('current')
  const request = useRef(0)

  const load = useCallback(async () => {
    if (example) {
      setSnapshot(EMPTY_SNAPSHOT)
      setError(null)
      setLoading(false)
      setBusy(false)
      return
    }
    const ticket = ++request.current
    setBusy(true)
    try {
      const [state, history] = await Promise.all([
        api.get<unknown>(STATE_PATH),
        api.get<unknown>(historyPath()),
      ])
      if (ticket !== request.current) return
      setSnapshot(reviewsFromPayloads(state, history))
      setError(null)
    } catch (caught) {
      if (ticket !== request.current) return
      setError(reviewLoadError(caught))
    } finally {
      if (ticket === request.current) {
        setBusy(false)
        setLoading(false)
      }
    }
  }, [example])

  useEffect(() => {
    void load()
    return () => {
      request.current += 1
    }
  }, [load])

  const listed = snapshot === null ? null : filterReviews(snapshot, view)
  const discards = listed?.discards ?? 0

  return (
    <div
      className="reviews-nav"
      aria-busy={loading}
      role={loading ? 'status' : undefined}
      aria-label={loading ? 'Cargando reviews' : undefined}
    >
      <div className="reviews-nav__head">
        <Typography.Title level={5} style={{ margin: 0 }}>
          Reviews
        </Typography.Title>
        {loading ? <FilterSkeleton /> : null}
        {!example && !loading && snapshot !== null ? (
          <div className="reviews-nav__filters" role="group" aria-label="Filtros de reviews">
            {REVIEW_VIEWS.map((id) => (
              <button
                key={id}
                type="button"
                className="reviews-nav__filter"
                aria-pressed={view === id}
                aria-label={filterName(id, discards)}
                onClick={() => setView(id)}
              >
                <span>{VIEW_LABEL[id]}</span>
                {id === 'dead' && discards > 0 ? (
                  <span className="reviews-nav__count">{discards}</span>
                ) : null}
              </button>
            ))}
          </div>
        ) : null}
        {!loading && error !== null ? (
          <Alert
            type="error"
            showIcon
            title="No se pudo leer el listado"
            description={error}
            action={
              <Button size="small" loading={busy} onClick={() => void load()}>
                Reintentar
              </Button>
            }
          />
        ) : null}
      </div>
      <div className="reviews-nav__body">
        {loading ? <RowsSkeleton /> : null}
        {example ? (
          <Typography.Text>En el ejemplo no hay reviews.</Typography.Text>
        ) : null}
        {!example && !loading && listed !== null ? (
          <ReviewList
            view={view}
            rows={listed.rows}
            finishedFrom={listed.finishedFrom}
            onOpen={(reviewKey) => openMainReview(containerApi, reviewKey)}
            onOpenTab={(reviewKey) => openReviewTab(containerApi, reviewKey)}
          />
        ) : null}
      </div>
    </div>
  )
}

function ReviewList({
  view,
  rows,
  finishedFrom,
  onOpen,
  onOpenTab,
}: {
  view: ReviewView
  rows: ReviewRow[]
  finishedFrom: number | null
  onOpen: (reviewKey: string) => void
  onOpenTab: (reviewKey: string) => void
}) {
  if (finishedFrom === null) {
    return (
      <section aria-label={VIEW_LABEL[view]}>
        {rows.length === 0 ? (
          <Typography.Paragraph type="secondary" className="reviews-nav__empty">
            No hay reviews en este estado.
          </Typography.Paragraph>
        ) : (
          <RowList rows={rows} onOpen={onOpen} onOpenTab={onOpenTab} />
        )}
      </section>
    )
  }
  const ongoing = rows.slice(0, finishedFrom)
  const finished = rows.slice(finishedFrom)
  return (
    <>
      <section aria-label="En curso">
        <h2 className="reviews-nav__heading">En curso</h2>
        {ongoing.length === 0 ? (
          <Typography.Paragraph type="secondary" className="reviews-nav__empty">
            No hay reviews en curso.
          </Typography.Paragraph>
        ) : (
          <RowList rows={ongoing} onOpen={onOpen} onOpenTab={onOpenTab} />
        )}
      </section>
      <section aria-label="Últimas terminadas">
        <h2 className="reviews-nav__heading">Últimas terminadas</h2>
        {finished.length === 0 ? (
          <Typography.Paragraph type="secondary" className="reviews-nav__empty">
            No hay reviews terminadas recientes.
          </Typography.Paragraph>
        ) : (
          <RowList rows={finished} onOpen={onOpen} onOpenTab={onOpenTab} />
        )}
      </section>
    </>
  )
}

function RowList({
  rows,
  onOpen,
  onOpenTab,
}: {
  rows: ReviewRow[]
  onOpen: (reviewKey: string) => void
  onOpenTab: (reviewKey: string) => void
}) {
  return (
    <ul className="reviews-nav__list">
      {rows.map((row, index) => (
        <li key={`${row.status}:${row.reviewKey}:${index}`}>
          <Dropdown
            trigger={['contextMenu']}
            menu={{
              items: [
                {
                  key: 'open-tab',
                  label: 'Abrir en pestaña nueva',
                  onClick: () => onOpenTab(row.reviewKey),
                },
              ],
            }}
          >
            <button
              type="button"
              className="reviews-nav__row"
              aria-haspopup="menu"
              onClick={() => onOpen(row.reviewKey)}
              onKeyDown={(event) => openContextMenu(event)}
            >
              <span className="reviews-nav__key">{row.reviewKey}</span>
              <span className="reviews-nav__status">{STATUS_LABEL[row.status]}</span>
              <span className="reviews-nav__engine">{engineText(row.engine)}</span>
            </button>
          </Dropdown>
        </li>
      ))}
    </ul>
  )
}

/** El menú del botón derecho también se abre con el teclado, anclado a la fila. */
function openContextMenu(event: KeyboardEvent<HTMLButtonElement>): void {
  if (event.key !== 'ContextMenu' && !(event.shiftKey && event.key === 'F10')) return
  event.preventDefault()
  const rect = event.currentTarget.getBoundingClientRect()
  event.currentTarget.dispatchEvent(
    new MouseEvent('contextmenu', {
      bubbles: true,
      cancelable: true,
      clientX: rect.left + 8,
      clientY: rect.bottom,
    }),
  )
}

function FilterSkeleton() {
  return (
    <div className="reviews-nav__filters" aria-hidden="true">
      {SKELETON_FILTERS.map((id) => (
        <Skeleton.Button key={id} active size="small" style={{ width: 108, height: 28 }} />
      ))}
    </div>
  )
}

function RowsSkeleton() {
  return (
    <ul className="reviews-nav__list" aria-hidden="true">
      {SKELETON_ROWS.map((id) => (
        <li key={id} className="reviews-nav__row reviews-nav__row--skeleton">
          <Skeleton.Input active size="small" style={{ width: '100%' }} />
          <Skeleton.Input active size="small" style={{ width: 88 }} />
          <Skeleton.Input active size="small" style={{ width: 72 }} />
        </li>
      ))}
    </ul>
  )
}

function openMainReview(api: DockviewApi, reviewKey: string): void {
  const params = { panel: 'review' as const, reviewKey }
  const existing = api.getPanel('review')
  if (existing) {
    // openOrActivate, si el panel ya existe, solo lo activa y no escribe la clave.
    existing.api.updateParameters(params)
    existing.api.setActive()
    return
  }
  const launch = api.getPanel('launch')
  openOrActivate(api, {
    id: 'review',
    component: 'review',
    title: 'Review',
    params,
    ...(launch ? { position: { referencePanel: launch.id, direction: 'within' } } : {}),
  })
}
