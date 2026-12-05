import { useEffect, useState, type ReactNode } from 'react'
import {
  CloseOutlined,
  ControlOutlined,
  QuestionCircleOutlined,
  SettingOutlined,
  UnorderedListOutlined,
} from '@ant-design/icons'
import type { IDockviewPanelHeaderProps } from 'dockview-react'

const ICONS: Record<string, ReactNode> = {
  sections: <UnorderedListOutlined />,
  settings: <SettingOutlined />,
  desk: <ControlOutlined />,
  nodeHelp: <QuestionCircleOutlined />,
}

export function WorkspaceTab({ api }: IDockviewPanelHeaderProps) {
  const [title, setTitle] = useState(api.title)
  const [isActive, setIsActive] = useState(api.isActive)

  useEffect(() => {
    const subs = [
      api.onDidTitleChange((event) => setTitle(event.title)),
      api.onDidActiveChange((event) => setIsActive(event.isActive)),
    ]
    return () => subs.forEach((sub) => sub.dispose())
  }, [api])

  const label = title ?? api.id

  return (
    <div className="dv-default-tab" data-active={isActive}>
      <span className="dv-default-tab-content tab-title">
        <span aria-hidden>{ICONS[String(api.component)] ?? <SettingOutlined />}</span>
        {label}
      </span>
      <button
        type="button"
        className="dv-default-tab-action"
        aria-label={`Cerrar ${label}`}
        onPointerDown={(event) => event.preventDefault()}
        onClick={(event) => {
          event.preventDefault()
          api.close()
        }}
      >
        <CloseOutlined />
      </button>
    </div>
  )
}

export const tabComponents = { workspaceTab: WorkspaceTab }
