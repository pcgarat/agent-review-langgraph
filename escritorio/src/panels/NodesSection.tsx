import { Alert, Button, Flex, Input, Typography } from 'antd'
import { QuestionCircleOutlined } from '@ant-design/icons'

import { engineChoices, withCurrent } from '@/config/choices'
import { isPristine, type DraftValue } from '@/config/draft'
import { NODE_SPECS, type NodeId, type NodeSpec } from '@/config/nodes'
import {
  parseNodePrompts,
  roleText,
  shownRoleText,
  withRoleText,
  type NodePromptDocument,
} from '@/config/nodePrompts'
import { useWorkspace } from '@/config/workspace'
import { SettingRow } from '@/panels/SettingRow'
import type { ListedRow } from '@/config/listing'

const { Paragraph, Text, Title } = Typography

export function NodesSection({
  rows,
  onHelp,
}: {
  rows: readonly ListedRow[]
  onHelp: (role: NodeId) => void
}) {
  const workspace = useWorkspace()
  const raw = workspace.values.node_prompts
  const document = parseNodePrompts(raw)
  const factory = factoryDocument(workspace.document?.factory?.node_prompts)
  const broken = typeof raw === 'string' && raw.trim() !== '' && document === null

  return (
    <div className="node-list">
      {broken ? (
        <Alert
          type="error"
          showIcon
          title="El documento de los nodos no se puede leer"
          description="Publicar así respondería 400. Restaura el valor de fábrica de la sección."
        />
      ) : null}
      {rows.map((row) => {
        const spec = NODE_SPECS.find((item) => item.model === row.name)
        if (spec === undefined) return null
        return (
          <NodeCard
            key={spec.id}
            spec={spec}
            row={row}
            text={shownRoleText(document, factory, spec.id)}
            otherEngine={row.otherEngine}
            disabled={workspace.publishing || broken}
            onHelp={() => onHelp(spec.id)}
            onText={(patch) =>
              workspace.update(
                'node_prompts',
                withRoleText(document, spec.id, { ...shownRoleText(document, factory, spec.id), ...patch }),
              )
            }
            onFactory={() => {
              const seed = roleText(factory, spec.id)
              workspace.update('node_prompts', withRoleText(document, spec.id, seed))
            }}
            factoryAway={
              factory !== null &&
              !sameText(shownRoleText(document, factory, spec.id), roleText(factory, spec.id))
            }
          />
        )
      })}
    </div>
  )
}

function NodeCard({
  spec,
  row,
  text,
  otherEngine,
  disabled,
  factoryAway,
  onHelp,
  onText,
  onFactory,
}: {
  spec: NodeSpec
  row: ListedRow
  text: { system?: string; instructions?: string }
  otherEngine: boolean
  disabled: boolean
  factoryAway: boolean
  onHelp: () => void
  onText: (patch: { system?: string; instructions?: string }) => void
  onFactory: () => void
}) {
  const workspace = useWorkspace()
  return (
    <section className="node-card" aria-labelledby={`node-${spec.id}-title`}>
      <Flex align="center" gap={8} wrap>
        <Title id={`node-${spec.id}-title`} level={5} style={{ margin: 0 }}>
          {spec.title}
        </Title>
        <Text type="secondary">
          nodo <Text code>{spec.node}</Text>
        </Text>
        {otherEngine ? <Text type="secondary">Otro motor</Text> : null}
        <Button
          type="text"
          icon={<QuestionCircleOutlined />}
          aria-label={`Cómo funciona ${spec.title}`}
          onClick={onHelp}
          style={{ marginInlineStart: 'auto' }}
        />
      </Flex>
      <SettingRow
        row={row}
        value={workspace.values[row.name]}
        initial={workspace.document?.initial[row.name]}
        changed={workspace.changes.includes(row.name)}
        awayFromPublished={
          !isPristine(row.kind, workspace.values[row.name], workspace.document?.initial[row.name])
        }
        awayFromFactory={
          workspace.document?.factory !== undefined &&
          row.name in workspace.document.factory &&
          !isPristine(row.kind, workspace.values[row.name], workspace.document.factory[row.name])
        }
        disabled={disabled}
        error={workspace.issue(row)}
        choices={choicesFor(row, workspace.values[row.name], workspace.document)}
        otherEngine={otherEngine}
        onChange={(value) => workspace.update(row.name, value)}
        onRestore={() => workspace.restore(row.name)}
        onFactory={() => workspace.toFactory(row.name)}
        onBlur={() => workspace.touch(row.name)}
      />
      {spec.id === 'cli' ? null : (
        <PromptField
          id={`node-${spec.id}-system`}
          label="Instrucciones de sistema"
          value={text.system ?? ''}
          disabled={disabled}
          onChange={(system) => onText({ system })}
        />
      )}
      <PromptField
        id={`node-${spec.id}-instructions`}
        label="Prompt"
        value={text.instructions ?? ''}
        disabled={disabled}
        onChange={(instructions) => onText({ instructions })}
      />
      <Paragraph type="secondary" style={{ marginBottom: 8 }}>
        {spec.fixed}
      </Paragraph>
      <Button size="small" onClick={onFactory} disabled={disabled || !factoryAway}>
        Restaurar valores
      </Button>
    </section>
  )
}

function PromptField({
  id,
  label,
  value,
  disabled,
  onChange,
}: {
  id: string
  label: string
  value: string
  disabled: boolean
  onChange: (value: string) => void
}) {
  return (
    <label className="node-field" htmlFor={id}>
      <Text strong>{label}</Text>
      <Input.TextArea
        id={id}
        value={value}
        disabled={disabled}
        autoSize={{ minRows: 4, maxRows: 16 }}
        onChange={(event) => onChange(event.target.value)}
      />
    </label>
  )
}

function choicesFor(
  row: ListedRow,
  value: DraftValue | undefined,
  document: ReturnType<typeof useWorkspace>['document'],
) {
  const dynamic = engineChoices(row, document?.engines)
  const options = dynamic ?? row.options
  if (options === undefined) return undefined
  return withCurrent(options, value, document?.initial[row.name])
}

function factoryDocument(raw: unknown): NodePromptDocument | null {
  if (raw === null || typeof raw !== 'object' || Array.isArray(raw)) return null
  return raw as NodePromptDocument
}

function sameText(
  left: { system?: string; instructions?: string },
  right: { system?: string; instructions?: string },
): boolean {
  return (left.system ?? '') === (right.system ?? '') && (left.instructions ?? '') === (right.instructions ?? '')
}

export function nodeRows(rows: readonly ListedRow[]): ListedRow[] {
  const models = new Set(NODE_SPECS.map((spec) => spec.model))
  return rows.filter((row) => models.has(row.name))
}
