import { Alert, Card, Empty, Tag, Typography } from 'antd'

import type { DeploymentItem } from '@/api/types'
import { deploymentBlocks } from '@/config/deployment'

export function DeploymentSection({
  items,
  announced,
  searching,
}: {
  items: readonly DeploymentItem[]
  announced: boolean
  searching: boolean
}) {
  const blocks = deploymentBlocks(items, searching)
  return (
    <>
      {!searching && !announced ? (
        <Alert
          type="info"
          showIcon
          style={{ margin: '12px 0' }}
          title="El worker no ha anunciado el entorno"
          description="Cuando esté en marcha, aquí se verá lo que tiene configurado. Publicar no cambia estas variables."
        />
      ) : null}
      {blocks.map((block) => {
        const titleId = `entorno-${block.key.replace(/[^a-z0-9]+/gi, '-')}`
        return (
          <section key={block.key} className="setting-block" aria-labelledby={titleId}>
            <Typography.Text id={titleId} className="setting-group__label">
              {block.title}
            </Typography.Text>
            <Card variant="outlined" className="setting-group" styles={{ body: { padding: 0 } }}>
              {block.items.map((item) => (
                <DeploymentRow key={item.name} item={item} />
              ))}
            </Card>
          </section>
        )
      })}
      {items.length === 0 && (searching || announced) ? (
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description={searching ? 'Ningún parámetro coincide.' : 'Esta sección no tiene parámetros.'}
        />
      ) : null}
    </>
  )
}

function DeploymentRow({ item }: { item: DeploymentItem }) {
  const labelId = `deploy-${item.name}-label`
  const helpId = `deploy-${item.name}-help`
  return (
    <article
      className="setting-row"
      data-testid={`deploy-${item.name}`}
      aria-labelledby={labelId}
      aria-describedby={helpId}
    >
      <div className="setting-row__name">
        <span id={labelId} className="setting-row__label">
          {item.label}
        </span>
        <Typography.Text className="setting-row__key" code>
          {item.name}
        </Typography.Text>
      </div>
      <div className="setting-row__control">
        {item.kind === 'secret' ? (
          <Tag color={item.configured ? 'success' : 'default'}>
            {item.configured ? 'Configurado' : 'Sin configurar'}
          </Tag>
        ) : (
          <Typography.Text className="setting-row__value">{shown(item.value)}</Typography.Text>
        )}
      </div>
      <p id={helpId} className="setting-row__help">
        {item.help}
      </p>
    </article>
  )
}

function shown(value: string | undefined): string {
  const text = value?.trim() ?? ''
  return text === '' ? 'Sin valor' : text
}
