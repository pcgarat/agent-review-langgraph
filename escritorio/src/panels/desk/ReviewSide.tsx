import type { ReactNode } from 'react'
import { Button, Typography } from 'antd'

import { NodeAccessView } from '@/config/NodeAccessView'
import { useWorkspace } from '@/config/workspace'
import { nodeDetail, type NodeDetail, type ReadingLimit } from '@/panels/desk/nodeDetail'
import { useReviewSession } from '@/panels/desk/reviewSession'

export function ReviewSide({
  nodeId,
  reviewKey,
  onPhoto,
  personas,
}: {
  nodeId: string
  reviewKey: string
  onPhoto: () => void
  personas?: readonly string[]
}) {
  const session = useReviewSession()
  const published = useWorkspace().document?.initial ?? null
  const detail = session !== null && session.reviewKey === reviewKey ? session.detail : null
  const model = nodeDetail({ nodeId, detail, published, personas })

  return (
    <div>
      <Button type="link" size="small" style={{ paddingInline: 0 }} onClick={onPhoto}>
        Ver la review
      </Button>
      {model.kind === 'plan' ? (
        <>
          <Title title={model.title} phase={model.phase} />
          {model.access.known ? (
            <Typography.Paragraph>Aún no hay salida.</Typography.Paragraph>
          ) : null}
          <NodeAccessView access={model.access} />
          {model.reads ? <Limits limits={model.limits} /> : null}
        </>
      ) : (
        <NodeDetailView model={model} />
      )}
    </div>
  )
}

export function NodeDetailView({ model }: { model: NodeDetail }) {
  if (model.kind === 'empty') {
    return <Typography.Paragraph>Sin el detalle de la review.</Typography.Paragraph>
  }
  if (model.kind === 'missing') {
    return (
      <>
        <Title title={model.title} />
        <Typography.Paragraph>Este nodo no está en el grafo.</Typography.Paragraph>
      </>
    )
  }
  if (model.kind === 'skipped') {
    return (
      <>
        <Title title={model.title} phase={model.phase} />
        <Typography.Paragraph>No se ejecutó.</Typography.Paragraph>
        <NodeAccessView access={model.access} />
      </>
    )
  }
  if (model.kind === 'done') {
    return (
      <>
        <Title title={model.title} phase={model.phase} />
        <NodeAccessView access={model.access} />
        <Section title="Cifras">
          <Typography.Paragraph style={{ marginBottom: 0 }}>{model.cifras}</Typography.Paragraph>
          {model.discarded.map((item) => (
            <Typography.Paragraph key={item.key} style={{ margin: '4px 0 0' }}>
              {item.text}
            </Typography.Paragraph>
          ))}
        </Section>
        <Section title="Lecturas">
          <Typography.Paragraph style={{ marginBottom: 0 }}>{model.lecturas}</Typography.Paragraph>
        </Section>
        <Section title="Gasto">
          <Typography.Paragraph style={{ marginBottom: 0 }}>{model.gasto}</Typography.Paragraph>
          {model.ajuste.map((line) => (
            <Typography.Paragraph key={line} style={{ margin: '4px 0 0' }}>
              {line}
            </Typography.Paragraph>
          ))}
        </Section>
        <Section title="Salida">
          <Typography.Paragraph style={{ marginBottom: 0, whiteSpace: 'pre-wrap' }}>
            {model.output.trim() === '' ? 'Este paso no dejó salida.' : model.output}
          </Typography.Paragraph>
        </Section>
      </>
    )
  }
  return (
    <>
      <Title title={model.title} phase={model.phase} />
      <Personas names={model.personas} />
      {model.access.known ? (
        <NodeAccessView access={model.access} />
      ) : (
        <Typography.Paragraph>No hay foto del arranque.</Typography.Paragraph>
      )}
      {model.reads ? <Limits limits={model.limits} /> : null}
    </>
  )
}

function Title({ title, phase }: { title: string; phase?: string }) {
  return (
    <>
      <Typography.Title level={5} style={{ marginTop: 8, marginBottom: 0 }}>
        {title}
      </Typography.Title>
      {phase !== undefined ? <Typography.Text type="secondary">{phase}</Typography.Text> : null}
    </>
  )
}

function Personas({ names }: { names: readonly string[] }) {
  if (names.length === 0) return null
  return <Typography.Paragraph style={{ marginBottom: 0 }}>{names.join(' · ')}</Typography.Paragraph>
}

function Limits({ limits }: { limits: readonly ReadingLimit[] }) {
  return (
    <Section title="Topes">
      {limits.length === 0 ? (
        <Typography.Paragraph style={{ marginBottom: 0 }}>Sin topes publicados.</Typography.Paragraph>
      ) : (
        <dl style={{ margin: 0 }}>
          {limits.map((limit) => (
            <div key={limit.label} style={{ marginTop: 8 }}>
              <dt>{limit.label}</dt>
              <dd style={{ margin: 0 }}>{limit.value}</dd>
            </div>
          ))}
        </dl>
      )}
    </Section>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section style={{ marginTop: 12 }}>
      <Typography.Text strong>{title}</Typography.Text>
      <div style={{ marginTop: 4 }}>{children}</div>
    </section>
  )
}
