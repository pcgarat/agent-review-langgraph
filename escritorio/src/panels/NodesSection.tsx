import { Alert, Button, Card, Flex, Input, Select, Switch, Typography } from 'antd'
import { QuestionCircleOutlined } from '@ant-design/icons'

import { engineChoices, fileModel, shownRoleModel, withShownModel } from '@/config/choices'
import { isPristine, type DraftValue } from '@/config/draft'
import { NODE_SPECS, type NodeId, type NodeSpec } from '@/config/nodes'
import {
  editedAway,
  editedKey,
  parseNodePrompts,
  restoredRoleText,
  roleText,
  shownRoleText,
  withRoleText,
  type NodePromptDocument,
  type RoleText,
} from '@/config/nodePrompts'
import { useWorkspace } from '@/config/workspace'
import { SettingRow } from '@/panels/SettingRow'
import type { ListedRow } from '@/config/listing'

const { Paragraph, Text, Title } = Typography

const CHOOSE_MODEL = 'Elige un modelo'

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
      {nodeBlocks(rows).map((block) => (
        <div key={block.title}>
          <Text className="setting-group__label">{block.title}</Text>
          <div className="node-list__cards">
            {block.rows.map((row) => {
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
                      withRoleText(document, spec.id, {
                        ...shownRoleText(document, factory, spec.id),
                        ...patch,
                      }),
                    )
                  }
                  onFactory={() => {
                    const shown = shownRoleText(document, factory, spec.id)
                    const seed = roleText(factory, spec.id)
                    workspace.update(
                      'node_prompts',
                      withRoleText(document, spec.id, restoredRoleText(shown, seed, editedKey(spec.id))),
                    )
                  }}
                  factoryAway={
                    factory !== null &&
                    editedAway(
                      shownRoleText(document, factory, spec.id),
                      roleText(factory, spec.id),
                      editedKey(spec.id),
                    )
                  }
                />
              )
            })}
          </div>
        </div>
      ))}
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
  text: RoleText
  otherEngine: boolean
  disabled: boolean
  factoryAway: boolean
  onHelp: () => void
  onText: (patch: RoleText) => void
  onFactory: () => void
}) {
  const workspace = useWorkspace()
  const engines = workspace.document?.engines
  const dial = workspace.values[row.name]
  const inherited = spec.engine === 'llm' ? fileModel(spec.id, engines) : null
  const shown = spec.engine === 'claude' ? claudeShown(dial) : shownRoleModel(dial, inherited)
  const open = shown !== null
  const options = withShownModel(engineChoices(row, engines) ?? [], shown)

  const commit = (next: string) => {
    const current = typeof dial === 'string' ? dial.trim() : ''
    if (spec.engine === 'llm' && current === '' && next === inherited) return
    workspace.update(row.name, next)
  }

  return (
    <Card
      variant="outlined"
      className="node-card"
      data-open={open ? 'true' : 'false'}
      data-changed={!open && workspace.changes.includes(row.name) ? 'true' : 'false'}
      data-testid={`node-${spec.id}`}
      aria-labelledby={`node-${spec.id}-title`}
      styles={{ body: { padding: open ? '12px 16px 16px' : '12px 16px' } }}
    >
      <Flex align="center" gap={8}>
        <Switch
          checked={open}
          disabled={disabled || !open}
          aria-label={`Participación de ${spec.title}`}
          onChange={(checked) => {
            if (!checked && spec.engine === 'llm') commit('off')
          }}
        />
        <Title id={`node-${spec.id}-title`} level={5} style={{ margin: 0 }}>
          {spec.title}
        </Title>
        {open ? (
          <Text type="secondary">
            nodo <Text code>{spec.node}</Text>
          </Text>
        ) : null}
        {open && otherEngine ? <Text type="secondary">Otro motor</Text> : null}
        <Button
          type="text"
          icon={<QuestionCircleOutlined />}
          aria-label={`Cómo funciona ${spec.title}`}
          onClick={onHelp}
          style={{ marginInlineStart: 'auto' }}
        />
      </Flex>
      {open ? (
        <>
          <SettingRow
            row={row}
            value={shown}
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
            choices={options}
            otherEngine={otherEngine}
            showPublished={false}
            placeholder={CHOOSE_MODEL}
            onChange={(value) => commit(String(value))}
            onRestore={() => workspace.restore(row.name)}
            onFactory={() => workspace.toFactory(row.name)}
            onBlur={() => workspace.touch(row.name)}
          />
          {editedKey(spec.id) === 'lens' ? (
            <>
              <PromptField
                id={`node-${spec.id}-lens`}
                label="Lente"
                value={text.lens ?? ''}
                disabled={disabled}
                onChange={(lens) => onText({ lens })}
              />
              <Paragraph type="secondary" style={{ marginBottom: 8 }}>
                El modelo recibe esta lente en el sistema, detrás del texto de presentación del rol.
                Dice qué hallazgo emitir y cuál callar; si el rol entra en la review lo decide la
                puerta de entrada. {spec.fixed}
              </Paragraph>
            </>
          ) : (
            <>
              <PromptField
                id={`node-${spec.id}-persona`}
                label="Revisor"
                value={text.persona ?? ''}
                disabled={disabled}
                onChange={(persona) => onText({ persona })}
              />
              <Paragraph type="secondary" style={{ marginBottom: 8 }}>
                El modelo sigue recibiendo el sistema y el prompt ya publicados. Esta ficha edita el
                documento del revisor. {spec.fixed}
              </Paragraph>
            </>
          )}
          <Button size="small" onClick={onFactory} disabled={disabled || !factoryAway}>
            Restaurar valores
          </Button>
        </>
      ) : (
        <Select
          className="node-card__model"
          aria-label={`Modelo de ${spec.title}`}
          placeholder={CHOOSE_MODEL}
          value={undefined}
          disabled={disabled}
          popupMatchSelectWidth={false}
          options={options}
          onChange={(next) => commit(String(next))}
        />
      )}
    </Card>
  )
}

function claudeShown(dial: DraftValue | undefined): string | null {
  if (typeof dial !== 'string') return null
  const choice = dial.trim()
  return choice === '' ? null : choice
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

function factoryDocument(raw: unknown): NodePromptDocument | null {
  if (raw === null || typeof raw !== 'object' || Array.isArray(raw)) return null
  return raw as NodePromptDocument
}

function nodeBlocks(rows: readonly ListedRow[]): { title: string; rows: ListedRow[] }[] {
  const specs = new Map(NODE_SPECS.map((spec) => [spec.model, spec]))
  const blocks = [
    {
      title: 'Revisores',
      match: (id: string) => specs.get(id)?.node === 'reviewer' && specs.get(id)?.engine === 'llm',
    },
    {
      title: 'Verificador y corrector',
      match: (id: string) => {
        const spec = specs.get(id)
        return spec?.id === 'verifier' || spec?.id === 'fixer'
      },
    },
    { title: 'Claude', match: (id: string) => specs.get(id)?.id === 'cli' },
  ]
  return blocks
    .map((block) => ({ title: block.title, rows: rows.filter((row) => block.match(row.name)) }))
    .filter((block) => block.rows.length > 0)
}

export function nodeRows(rows: readonly ListedRow[]): ListedRow[] {
  const models = new Set(NODE_SPECS.map((spec) => spec.model))
  return rows.filter((row) => models.has(row.name))
}
