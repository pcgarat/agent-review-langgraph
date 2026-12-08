import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Card, Flex, Input, Select, Switch, Typography } from 'antd'
import { QuestionCircleOutlined } from '@ant-design/icons'

import { NodeAccessView } from '@/config/NodeAccessView'
import { roleAccess } from '@/config/nodeAccess'
import { engineChoices, shownRoleModel, withShownModel } from '@/config/choices'
import { isPristine, type DraftValue } from '@/config/draft'
import { NODE_SPECS, type NodeId, type NodeSpec } from '@/config/nodes'
import {
  editedAway,
  isPersona,
  parseNodePrompts,
  restoredRoleText,
  roleText,
  shownRoleText,
  withRoleText,
  type NodePromptDocument,
  type RoleText,
} from '@/config/nodePrompts'
import { useWorkspace } from '@/config/workspace'
import { api } from '@/api/client'
import { SettingRow } from '@/panels/SettingRow'
import type { ListedRow } from '@/config/listing'

const { Paragraph, Text, Title } = Typography

const CHOOSE_MODEL = 'Elige un modelo'

interface AssemblySection {
  name: string
  owner: string
  channel: string
  chars: number
  text: string
}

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
                      withRoleText(document, spec.id, restoredRoleText(shown, seed, 'guide')),
                    )
                  }}
                  factoryAway={
                    isPersona(spec.id) &&
                    factory !== null &&
                    editedAway(
                      shownRoleText(document, factory, spec.id),
                      roleText(factory, spec.id),
                      'guide',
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
  const shown = spec.engine === 'claude' ? claudeShown(dial) : shownRoleModel(dial)
  const open = shown !== null
  const options = withShownModel(engineChoices(row, engines, workspace.values.models_registry) ?? [], shown)

  const commit = (next: string) => {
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
      <NodeAccessView compact access={roleAccess(spec.id, workspace.values)} />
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
          {isPersona(spec.id) ? (
            <>
              <PromptField
                id={`node-${spec.id}-guide`}
                label="Guía"
                value={text.guide ?? ''}
                disabled={disabled}
                onChange={(guide) => onText({ guide })}
              />
              <Paragraph type="secondary" style={{ marginBottom: 8 }}>
                El modelo recibe esta guía dentro de la hoja ensamblada. Si el rol entra en la
                review lo decide la puerta de entrada. {spec.fixed}
              </Paragraph>
              <AssemblyView role={spec.id} guide={text.guide ?? ''} />
              <Button size="small" onClick={onFactory} disabled={disabled || !factoryAway}>
                Restaurar valores
              </Button>
            </>
          ) : (
            <Paragraph type="secondary" style={{ marginBottom: 8 }}>
              El modelo recibe el sistema y el prompt publicados. El documento del rol está en la
              ayuda, de solo lectura. {spec.fixed}
            </Paragraph>
          )}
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

function AssemblyView({ role, guide }: { role: NodeId; guide: string }) {
  const [sections, setSections] = useState<AssemblySection[] | null>(null)
  const requestId = useRef(0)
  useEffect(() => {
    const id = ++requestId.current
    if (guide.trim() === '') {
      setSections(null)
      return
    }
    setSections(null)
    const handle = setTimeout(() => {
      api
        .post<{ sections: AssemblySection[] }>(`/api/config/node-prompts/${role}/preview`, { guide })
        .then((body) => {
          if (requestId.current === id) setSections(body.sections)
        })
        .catch(() => {
          if (requestId.current === id) setSections(null)
        })
    }, 400)
    return () => {
      clearTimeout(handle)
      requestId.current += 1
    }
  }, [role, guide])
  if (sections === null) return null
  return (
    <div className="node-assembly">
      {sections.map((section) => (
        <label key={section.name} className="node-field">
          <Text type="secondary">
            {section.name} · {section.owner} · {section.channel} · {section.chars}
          </Text>
          <Input.TextArea value={section.text} readOnly autoSize={{ minRows: 2, maxRows: 8 }} />
        </label>
      ))}
    </div>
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
