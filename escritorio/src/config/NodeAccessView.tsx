import type { ReactNode } from 'react'
import { Typography } from 'antd'

import type { NodeAccess } from '@/config/nodeAccess'

const { Paragraph, Text } = Typography

export function NodeAccessView({ access, compact = false }: { access: NodeAccess; compact?: boolean }) {
  if (!access.known && access.sandbox === 'desconocido') {
    if (compact) return <Text type="secondary">Sin foto del arranque.</Text>
    return (
      <Section title="Acceso">
        <Paragraph style={{ marginBottom: 0 }}>No hay foto del arranque.</Paragraph>
      </Section>
    )
  }
  if (compact) {
    return (
      <div className="node-access" data-testid="node-access">
        <Text type="secondary">
          Herramientas: <ToolsInline access={access} />
        </Text>
        <Text type="secondary">
          Sandbox: <SandboxInline access={access} />
        </Text>
      </div>
    )
  }
  return (
    <>
      <Section title="Herramientas">
        <ToolsBlock access={access} />
      </Section>
      <Section title="Sandbox">
        <SandboxBlock access={access} />
      </Section>
    </>
  )
}

function ToolsInline({ access }: { access: NodeAccess }) {
  if (access.byPersona.length > 0) {
    return access.byPersona.map((item, index) => (
      <span key={item.id}>
        {index > 0 ? '; ' : null}
        {item.title}: {item.tools.length === 0 ? 'ninguna' : <ToolCodes tools={item.tools} />}
      </span>
    ))
  }
  if (access.tools.length === 0) return 'ninguna'
  return <ToolCodes tools={access.tools} />
}

function ToolsBlock({ access }: { access: NodeAccess }) {
  if (!access.known) return <Paragraph style={{ marginBottom: 0 }}>No hay foto del arranque.</Paragraph>
  if (access.byPersona.length > 0) {
    return (
      <ul style={{ margin: 0, paddingInlineStart: 18 }}>
        {access.byPersona.map((item) => (
          <li key={item.id}>
            {item.title}:{' '}
            {item.tools.length === 0 ? 'ninguna' : <ToolCodes tools={item.tools} />}
          </li>
        ))}
      </ul>
    )
  }
  if (access.tools.length === 0) return <Paragraph style={{ marginBottom: 0 }}>Ninguna.</Paragraph>
  return (
    <ul style={{ margin: 0, paddingInlineStart: 18 }}>
      {access.tools.map((tool) => (
        <li key={tool}>
          <Text code>{tool}</Text>
        </li>
      ))}
    </ul>
  )
}

function SandboxInline({ access }: { access: NodeAccess }) {
  if (access.sandbox === 'desconocido') return 'sin foto del arranque'
  const label = access.sandbox === 'si' ? 'sí' : 'no'
  if (access.sandboxNote === undefined) return label
  return (
    <>
      {label} · {access.sandboxNote}
    </>
  )
}

function SandboxBlock({ access }: { access: NodeAccess }) {
  if (access.sandbox === 'desconocido') {
    return <Paragraph style={{ marginBottom: 0 }}>No hay foto del arranque.</Paragraph>
  }
  return (
    <>
      <Paragraph style={{ marginBottom: 0 }}>{access.sandbox === 'si' ? 'Sí.' : 'No.'}</Paragraph>
      {access.sandboxNote !== undefined ? (
        <Paragraph style={{ margin: '4px 0 0' }}>{access.sandboxNote}</Paragraph>
      ) : null}
    </>
  )
}

function ToolCodes({ tools }: { tools: readonly string[] }) {
  return tools.map((tool, index) => (
    <span key={tool}>
      {index > 0 ? ', ' : null}
      <Text code>{tool}</Text>
    </span>
  ))
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section style={{ marginTop: 12 }}>
      <Text strong>{title}</Text>
      <div style={{ marginTop: 4 }}>{children}</div>
    </section>
  )
}
