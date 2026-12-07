import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import { Alert, App, Button, Flex, Skeleton, Tag, Typography } from 'antd'

import { api } from '@/api/client'
import { useWorkspace } from '@/config/workspace'
import {
  actionLabel,
  decisionPath,
  describeDecisionError,
  outcomesFor,
  pauseTitle,
  PUBLICATION_BATCHES,
  humanPauses,
  type BandejaItem,
  type BandejaPending,
  type DecisionBody,
  type DecisionFailure,
  type DecisionOutcome,
} from '@/panels/desk/bandeja'
import { getBandejaSnapshot, loadBandeja, reloadBandeja, subscribeBandeja } from '@/panels/desk/bandejaStore'
import { decisionSelection, subscribeDecision, type DecisionSelection } from '@/panels/desk/decisionSelection'
import { useSession } from '@/session/session'

function when(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleString('es')
}

function itemOf(items: readonly BandejaItem[], selection: DecisionSelection): BandejaItem | null {
  return (
    humanPauses(items).find(
      (item) => item.review_key === selection.reviewKey && item.pause_id === selection.pauseId,
    ) ?? null
  )
}

function useIsExample(): boolean {
  try {
    return useWorkspace().mode === 'example'
  } catch {
    return false
  }
}

export function DecisionCard() {
  const example = useIsExample()
  const snapshot = useSyncExternalStore(subscribeBandeja, getBandejaSnapshot)
  const selection = useSyncExternalStore(subscribeDecision, decisionSelection)

  useEffect(() => {
    if (example) return
    void loadBandeja()
    const timer = window.setInterval(() => void reloadBandeja(), 4000)
    return () => window.clearInterval(timer)
  }, [example])

  if (example) {
    return (
      <div className="panel-scroll">
        <Typography.Text>En el ejemplo no se toca el servidor.</Typography.Text>
      </div>
    )
  }

  if (snapshot.view === null && (snapshot.status === 'idle' || snapshot.status === 'loading')) {
    return (
      <div className="panel-scroll" aria-busy="true">
        <Skeleton active title paragraph={{ rows: 4 }} />
        <Skeleton active title paragraph={{ rows: 3 }} />
      </div>
    )
  }

  if (snapshot.status === 'error' && snapshot.view === null) {
    return (
      <div className="panel-scroll">
        <Alert
          type="error"
          showIcon
          title={snapshot.error ?? 'No se pudo leer la bandeja.'}
          action={
            <Button size="small" onClick={() => void reloadBandeja()}>
              Reintentar
            </Button>
          }
        />
      </div>
    )
  }

  if (selection === null || snapshot.view === null) {
    return (
      <div className="panel-scroll">
        <Typography.Text>Elige una pausa en la Bandeja.</Typography.Text>
      </div>
    )
  }

  const item = itemOf(snapshot.view.items, selection)
  return (
    <DecisionForm
      key={`${selection.reviewKey}:${selection.pauseId}`}
      reviewKey={selection.reviewKey}
      item={item}
      example={example}
    />
  )
}

function DecisionForm({
  reviewKey,
  item,
  example,
}: {
  reviewKey: string
  item: BandejaItem | null
  example: boolean
}) {
  const { message } = App.useApp()
  const { isOperador } = useSession()
  const [marks, setMarks] = useState<Record<string, DecisionOutcome>>({})
  const [busy, setBusy] = useState(false)
  const [failure, setFailure] = useState<DecisionFailure | null>(null)
  const sending = useRef(false)
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])

  const submit = (body: DecisionBody) => {
    if (sending.current) return
    if (example) {
      message.info('En el ejemplo no se toca el servidor.')
      return
    }
    const marked = item?.pause_id ? { ...body, pause_id: item.pause_id } : body
    sending.current = true
    setBusy(true)
    void api
      .post(decisionPath(reviewKey), marked)
      .then(() => {
        if (mounted.current) setFailure(null)
      })
      .catch((caught: unknown) => {
        if (mounted.current) setFailure(describeDecisionError(caught))
      })
      .finally(() => {
        sending.current = false
        if (mounted.current) setBusy(false)
        void reloadBandeja()
      })
  }

  return (
    <div className="panel-scroll">
      {failure !== null ? (
        <Alert
          role="alert"
          type={failure.tone}
          showIcon
          closable={false}
          style={{ marginBottom: 12 }}
          title={failure.title}
          description={failure.body}
        />
      ) : null}
      {item === null ? (
        <Typography.Text>Esta pausa ya no espera una decisión.</Typography.Text>
      ) : (
        <DecisionDetails
          item={item}
          isOperador={isOperador}
          marks={marks}
          busy={busy}
          onMark={(findingId, outcome) => setMarks((previous) => ({ ...previous, [findingId]: outcome }))}
          onSubmit={submit}
        />
      )}
    </div>
  )
}

function DecisionDetails({
  item,
  isOperador,
  marks,
  busy,
  onMark,
  onSubmit,
}: {
  item: BandejaItem
  isOperador: boolean
  marks: Record<string, DecisionOutcome>
  busy: boolean
  onMark: (findingId: string, outcome: DecisionOutcome) => void
  onSubmit: (body: DecisionBody) => void
}) {
  const decided = item.pending.flatMap((finding) => {
    const outcome = marks[finding.finding_id]
    return outcome === undefined ? [] : [{ finding_id: finding.finding_id, outcome }]
  })
  const complete = decided.length === item.pending.length && item.pending.length > 0

  return (
    <>
      <Typography.Title level={5} style={{ marginTop: 0 }}>
        {pauseTitle(item)}
      </Typography.Title>
      <Typography.Paragraph>
        <Typography.Text code>{item.review_key}</Typography.Text>
        <Typography.Text type="secondary"> · {when(item.created_at)}</Typography.Text>
      </Typography.Paragraph>
      {item.pending.map((finding) => (
        <FindingRow
          key={finding.finding_id}
          finding={finding}
          pauseKind={item.pause_kind}
          chosen={marks[finding.finding_id]}
          canDecide={isOperador}
          busy={busy}
          onChoose={(outcome) => onMark(finding.finding_id, outcome)}
        />
      ))}
      {isOperador ? (
        <Flex gap={8} wrap align="center">
          {item.pause_kind === 'publication' ? (
            <>
              <Typography.Text type="secondary">Lote:</Typography.Text>
              {PUBLICATION_BATCHES.map((option) => (
                <Button key={option.batch} size="small" disabled={busy} onClick={() => onSubmit({ batch: option.batch })}>
                  {option.label}
                </Button>
              ))}
            </>
          ) : null}
          <Button type="primary" size="small" disabled={busy || !complete} loading={busy} onClick={() => onSubmit({ items: decided })}>
            Enviar
          </Button>
        </Flex>
      ) : (
        <Typography.Text type="secondary">Solo el rol operador responde.</Typography.Text>
      )}
    </>
  )
}

function FindingRow({
  finding,
  pauseKind,
  chosen,
  canDecide,
  busy,
  onChoose,
}: {
  finding: BandejaPending
  pauseKind: string | null
  chosen: DecisionOutcome | undefined
  canDecide: boolean
  busy: boolean
  onChoose: (outcome: DecisionOutcome) => void
}) {
  return (
    <div style={{ paddingBlock: 12, borderBottom: '1px solid var(--ant-color-border-secondary)' }}>
      <Typography.Paragraph style={{ marginBottom: 4 }}>
        <Tag>{finding.severity}</Tag>
        <Typography.Text strong>{finding.title}</Typography.Text>
      </Typography.Paragraph>
      <Typography.Paragraph type="secondary" style={{ marginBottom: 4 }}>
        <Typography.Text code>
          {finding.file}:{finding.line}
        </Typography.Text>
        {finding.code_url ? (
          <Typography.Link href={finding.code_url} target="_blank" rel="noreferrer noopener" style={{ marginInlineStart: 8 }}>
            ver el código
          </Typography.Link>
        ) : null}
        {finding.reason ? <span> · {finding.reason}</span> : null}
      </Typography.Paragraph>
      {finding.why_it_matters ? <Typography.Paragraph>{finding.why_it_matters}</Typography.Paragraph> : null}
      {pauseKind !== 'publication' && finding.proposed_action ? (
        <Typography.Paragraph type="secondary">
          Acción propuesta: {actionLabel(finding.proposed_action)}
        </Typography.Paragraph>
      ) : null}
      {canDecide ? (
        <Flex gap={8} wrap>
          {outcomesFor(pauseKind).map((option) => (
            <Button
              key={option.outcome}
              size="small"
              type={chosen === option.outcome ? 'primary' : 'default'}
              aria-pressed={chosen === option.outcome}
              disabled={busy}
              onClick={() => onChoose(option.outcome)}
            >
              {option.label}
            </Button>
          ))}
        </Flex>
      ) : null}
    </div>
  )
}
