import { useCallback, useEffect, useMemo, useState } from 'react'
import { Button, Dropdown, Flex, Layout, Segmented, Skeleton, Tooltip } from 'antd'
import { QuestionCircleOutlined } from '@ant-design/icons'
import {
  DockviewReact,
  type DockviewApi,
  type DockviewReadyEvent,
  type IDockviewPanelProps,
  themeAbyss,
  themeLight,
} from 'dockview-react'

import logoClaro from '@/assets/logo-claro.png'
import logo from '@/assets/logo.png'
import { menuOf, sectionSpec, type SectionId } from '@/config/catalog'
import { useWorkspace } from '@/config/workspace'
import { activeView, helpTargetFor } from '@/help/context'
import { HelpProvider, type HelpOpener } from '@/help/HelpContext'
import { HOME, loadHelpIndex } from '@/help/helpApi'
import { openHelpPanel } from '@/help/openHelp'
import { PendingChanges } from '@/panels/PendingChanges'
import { openStackLog } from '@/workspace/stackLog'
import { PanelErrorBoundary } from '@/layout/PanelErrorBoundary'
import { FocusProvider, type Area } from '@/layout/ui'
import { useDockviewThemeVars } from '@/layout/useDockviewTheme'
import { usePersistentLayout } from '@/layout/usePersistentLayout'
import { tabComponents, WorkspaceTab } from '@/layout/WorkspaceTab'
import { useSession } from '@/session/session'
import { panelComponents } from '@/workspace/registry'
import {
  ensureCurrentNav,
  holdNavWidth,
  layoutArea,
  panelCloses,
  resetActiveLayout,
  restoreLayout,
  saveLayout,
  showConfiguration,
  showDesk,
  showSection,
} from '@/workspace/layout'

interface AppShellProps {
  dark: boolean
  onToggleTheme: () => void
}

export function AppShell({ dark, onToggleTheme }: AppShellProps) {
  const [api, setApi] = useState<DockviewApi | null>(null)
  const [area, setArea] = useState<Area>('config')
  const themeVars = useDockviewThemeVars(dark)
  const workspace = useWorkspace()
  const { user, signOut } = useSession()

  const dockviewTheme = useMemo(
    () => ({
      ...(dark ? themeAbyss : themeLight),
      name: 'app',
      className: `dockview-theme-${dark ? 'abyss' : 'light'}`,
      colorScheme: dark ? ('dark' as const) : ('light' as const),
      tabAnimation: 'smooth' as const,
    }),
    [dark],
  )

  const components = useMemo(
    () =>
      Object.fromEntries(
        Object.entries(panelComponents).map(([key, Component]) => [
          key,
          (props: IDockviewPanelProps) => (
            <PanelErrorBoundary
              panelId={props.api.id}
              closable={panelCloses(props.api.id)}
              onClose={() => props.containerApi.getPanel(props.api.id)?.api.close()}
            >
              <Component {...props} />
            </PanelErrorBoundary>
          ),
        ]),
      ),
    [],
  )

  const syncArea = useCallback((_dock: DockviewApi) => {
    setArea(layoutArea())
  }, [])

  usePersistentLayout(api, syncArea)

  const handleReady = (event: DockviewReadyEvent) => {
    if (event.api.panels.length === 0) restoreLayout(event.api)
    ensureCurrentNav(event.api)
    if (layoutArea() === 'config') {
      const nav = event.api.getPanel(menuOf(workspace.section))
      if (nav && !nav.api.isVisible) {
        nav.api.setActive()
        event.api.getPanel('settings')?.api.setActive()
      }
    }
    saveLayout(event.api)
    setApi(event.api)
    setArea(layoutArea())
  }

  useEffect(() => {
    if (api === null) return
    const panel = api.getPanel('settings')
    if (panel === undefined) return
    const title = sectionSpec(workspace.section).title
    if (panel.api.title !== title) panel.api.setTitle(title)
  }, [api, workspace.section])

  useEffect(() => {
    if (api === null || layoutArea() === 'desk') return
    const panel = api.getPanel(menuOf(workspace.section))
    if (!panel || panel.api.isVisible) return
    const returnFocus = document.activeElement
    panel.api.setActive()
    if (returnFocus instanceof HTMLElement) returnFocus.focus()
  }, [api, workspace.section])

  const focus = useCallback(
    (next: Area) => {
      if (api === null) return
      if (next === 'desk') showDesk(api)
      else showConfiguration(api)
      syncArea(api)
    },
    [api, syncArea],
  )

  useEffect(() => {
    if (api === null) return
    const frame = window.requestAnimationFrame(() => holdNavWidth(api))
    return () => window.cancelAnimationFrame(frame)
  }, [api, workspace.pendingCount])

  useEffect(() => {
    if (workspace.pendingCount === 0) return
    const onLeave = (event: BeforeUnloadEvent) => {
      event.preventDefault()
    }
    window.addEventListener('beforeunload', onLeave)
    return () => window.removeEventListener('beforeunload', onLeave)
  }, [workspace.pendingCount])

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
        event.preventDefault()
        workspace.publish()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [workspace])

  const help = useMemo<HelpOpener>(
    () => ({
      open: (target) => {
        if (api !== null) openHelpPanel(api, target)
      },
      openForActive: () => {
        if (api === null) return
        // Se mira el foco antes de esperar al índice: abrir la ayuda lo cambia.
        const view = activeView(api)
        loadHelpIndex()
          .then((index) => openHelpPanel(api, helpTargetFor(view, index)))
          .catch(() => openHelpPanel(api, HOME))
      },
    }),
    [api],
  )

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'F1' || event.ctrlKey || event.metaKey || event.altKey) return
      event.preventDefault()
      help.openForActive()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [help])

  const roleLabel =
    workspace.mode === 'example' ? 'Datos de ejemplo' : user?.role === 'operador' ? 'Operador' : 'Lectura'

  return (
    <FocusProvider focus={focus}>
      <HelpProvider value={help}>
      <div className="workspace" data-app-theme={dark ? 'dark' : 'light'} style={themeVars}>
        <Layout style={{ height: '100%', background: 'transparent' }}>
          <Layout.Header className="title-bar">
            <img
              className="title-bar__logo"
              src={dark ? logo : logoClaro}
              alt="Agent Code Reviewer"
            />
            <Segmented
              value={area}
              onChange={(next) => focus(next as Area)}
              options={[
                { label: 'Configuración', value: 'config' },
                { label: 'Panel de control', value: 'desk' },
              ]}
            />
            <Flex gap={8} align="center" style={{ marginInlineStart: 'auto' }}>
              <Tooltip title="Ayuda de esta pantalla (F1)">
                <Button
                  aria-label="Ayuda de esta pantalla"
                  aria-keyshortcuts="F1"
                  icon={<QuestionCircleOutlined />}
                  onClick={() => help.openForActive()}
                />
              </Tooltip>
              <Dropdown
                menu={{
                  items: [
                    {
                      key: 'reset',
                      label: 'Restablecer disposición',
                      onClick: () => {
                        if (api === null) return
                        resetActiveLayout(api)
                        saveLayout(api)
                        syncArea(api)
                      },
                    },
                    {
                      key: 'theme',
                      label: dark ? 'Usar tema claro' : 'Usar tema oscuro',
                      onClick: onToggleTheme,
                    },
                  ],
                }}
              >
                <Button>Ver</Button>
              </Dropdown>
              <Button onClick={() => void signOut()}>Salir</Button>
            </Flex>
          </Layout.Header>
          <Layout.Content className="workspace__dock">
            <div className="workspace__dock-main">
              <DockviewReact
                theme={dockviewTheme}
                components={components}
                tabComponents={tabComponents}
                defaultTabComponent={WorkspaceTab}
                onReady={handleReady}
              />
            </div>
            <PendingChanges
              onReveal={(section) => revealChange(api, workspace, section)}
              onOpenLog={() => {
                if (api !== null) openStackLog(api, 'settings')
              }}
            />
          </Layout.Content>
          <footer className="status-bar">
            <span>{workspace.mode === 'example' ? 'Ejemplo, sin servidor' : 'Conectado'}</span>
            <span>
              {workspace.document === null ? 'Sin revisión' : `Revisión ${workspace.document.revision}`}
            </span>
            <span aria-live="polite">
              {workspace.pendingCount === 0 ? 'Nada pendiente' : `${workspace.pendingCount} sin publicar`}
            </span>
            <span>{roleLabel}</span>
          </footer>
        </Layout>
      </div>
      </HelpProvider>
    </FocusProvider>
  )
}

function revealChange(
  api: DockviewApi | null,
  workspace: { setQuery: (query: string) => void; setSection: (section: SectionId) => void },
  section: SectionId,
): void {
  if (api !== null && showSection(api, section) === 'pinned') return
  workspace.setQuery('')
  workspace.setSection(section)
}

export function ShellSkeleton() {
  return (
    <div className="workspace" style={{ padding: 16 }} aria-busy="true">
      <Skeleton.Input active style={{ width: 280, marginBottom: 16 }} />
      <Skeleton active paragraph={{ rows: 8 }} />
    </div>
  )
}
