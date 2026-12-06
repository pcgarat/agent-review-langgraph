import { useLayoutEffect, type KeyboardEvent } from 'react'
import { Dropdown, Typography } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'

import { sectionsForMenu, selectedEngine, type MenuId, type SectionId } from '@/config/catalog'
import { countBySection, selectedProvider } from '@/config/deployment'
import { sectionCounts } from '@/config/listing'
import { preferredSection, rememberSection } from '@/config/navMemory'
import { useWorkspace } from '@/config/workspace'
import { openSectionTab } from '@/workspace/layout'

interface NavParams {
  menu?: MenuId
}

const LABELS: Record<MenuId, string> = {
  general: 'Secciones de Revisión',
  grafo: 'Secciones de Grafo',
  parametros: 'Secciones de Despliegue',
}

export function SectionNav({ api, params, containerApi }: IDockviewPanelProps<NavParams>) {
  const menu = params.menu
  const workspace = useWorkspace()
  const provider = selectedProvider(workspace.document?.deployment?.items ?? [])
  const dialCounts = sectionCounts(workspace.rows, selectedEngine(workspace.values), provider)
  const deploymentCounts = countBySection(workspace.document?.deployment?.items ?? [], provider)
  const counts: Partial<Record<SectionId, number>> = { ...dialCounts }
  for (const [id, count] of Object.entries(deploymentCounts) as [SectionId, number][]) {
    counts[id] = (counts[id] ?? 0) + count
  }
  const visible = menu === undefined ? [] : sectionsForMenu(menu, { counts, current: workspace.section })
  const visibleKey = visible.map((section) => section.id).join('\0')

  useLayoutEffect(() => {
    if (menu === undefined) return
    const align = () => {
      const ids = visibleKey === '' ? [] : (visibleKey.split('\0') as SectionId[])
      if (ids.includes(workspace.section)) {
        rememberSection(workspace.section)
        if (workspace.menu !== menu) workspace.showMenu(menu)
        return
      }
      const next = preferredSection(menu, ids)
      if (next !== null) {
        workspace.setSection(next)
        return
      }
      if (workspace.menu !== menu) workspace.showMenu(menu)
    }
    if (api.isVisible) align()
    const sub = api.onDidVisibilityChange((event) => {
      if (event.isVisible) align()
    })
    return () => sub.dispose()
  }, [api, menu, visibleKey, workspace.section, workspace.menu, workspace.setSection, workspace.showMenu])

  if (menu === undefined) return null

  return (
    <nav className="panel-scroll section-nav" aria-label={LABELS[menu]}>
      {visible.length === 0 ? (
        <Typography.Text type="secondary">Todavía no hay secciones.</Typography.Text>
      ) : (
        visible.map((section) => {
          const current = section.id === workspace.section
          const count = counts[section.id] ?? 0
          return (
            <Dropdown
              key={section.id}
              trigger={['contextMenu']}
              menu={{
                items: [
                  {
                    key: 'open-tab',
                    label: 'Abrir en pestaña nueva',
                    onClick: () => openSectionTab(containerApi, section.id),
                  },
                ],
              }}
            >
              <button
                type="button"
                className="section-button"
                aria-current={current ? 'true' : undefined}
                aria-haspopup="menu"
                onClick={() => {
                  workspace.setSection(section.id)
                  containerApi.getPanel('settings')?.api.setActive()
                }}
                onKeyDown={(event) => openContextMenu(event)}
              >
                <span>{section.title}</span>
                {count > 0 ? <span className="section-item__count">{count}</span> : null}
              </button>
            </Dropdown>
          )
        })
      )}
    </nav>
  )
}

/** El menú del botón derecho también se abre con el teclado, anclado al título. */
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
