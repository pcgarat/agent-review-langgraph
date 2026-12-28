import { useEffect, useRef, useState, type ReactNode } from 'react'
import {
  AppstoreOutlined,
  AuditOutlined,
  CloseOutlined,
  FileSearchOutlined,
  InboxOutlined,
  NodeIndexOutlined,
  QuestionCircleOutlined,
  RobotOutlined,
  RocketOutlined,
  SettingOutlined,
  SlidersOutlined,
  UnorderedListOutlined,
} from '@ant-design/icons'
import type { IDockviewPanelHeaderProps } from 'dockview-react'

import { sectionSpec } from '@/config/catalog'
import { useWorkspace } from '@/config/workspace'
import { panelCloses } from '@/workspace/layout'

const ICONS: Record<string, ReactNode> = {
  general: <AppstoreOutlined />,
  grafo: <NodeIndexOutlined />,
  parametros: <SlidersOutlined />,
  settings: <SettingOutlined />,
  lanzar: <RocketOutlined />,
  reviews: <UnorderedListOutlined />,
  bandeja: <InboxOutlined />,
  launch: <RocketOutlined />,
  review: <FileSearchOutlined />,
  decision: <AuditOutlined />,
  nodeHelp: <QuestionCircleOutlined />,
  analyst: <RobotOutlined />,
}

export function WorkspaceTab({ api }: IDockviewPanelHeaderProps) {
  const section = useWorkspace().section
  const [title, setTitle] = useState(api.title)
  const [isActive, setIsActive] = useState(api.isActive)
  const root = useRef<HTMLDivElement>(null)
  const closable = panelCloses(api.id)
  const followsMenu = api.id === 'settings'

  useEffect(() => {
    const subs = [
      api.onDidTitleChange((event) => setTitle(event.title)),
      api.onDidActiveChange((event) => setIsActive(event.isActive)),
    ]
    return () => subs.forEach((sub) => sub.dispose())
  }, [api])

  useEffect(() => {
    if (closable) return
    const tab = root.current?.closest('[role="tab"]')
    if (tab === null || tab === undefined) return
    const keep = (event: Event) => {
      const key = (event as KeyboardEvent).key
      if (key !== 'Delete' && key !== 'Backspace') return
      event.preventDefault()
      event.stopPropagation()
    }
    tab.addEventListener('keydown', keep)
    return () => tab.removeEventListener('keydown', keep)
  }, [closable])

  const label = followsMenu ? sectionSpec(section).title : (title ?? api.id)

  return (
    <div ref={root} className="dv-default-tab" data-active={isActive} data-panel-id={api.id}>
      <span className="dv-default-tab-content tab-title">
        <span aria-hidden>{ICONS[api.id.split(':', 1)[0] ?? api.id] ?? <SettingOutlined />}</span>
        {label}
      </span>
      {closable ? (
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
      ) : null}
    </div>
  )
}

export const tabComponents = { workspaceTab: WorkspaceTab }
