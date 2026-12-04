import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Button, Dropdown, Flex, Layout, Segmented, Skeleton, Typography } from 'antd'
import {
  DockviewReact,
  type DockviewApi,
  type DockviewReadyEvent,
  type IDockviewPanelProps,
  themeAbyss,
  themeLight,
} from 'dockview-react'

import { useWorkspace } from '@/config/workspace'
import { PanelErrorBoundary } from '@/layout/PanelErrorBoundary'
import { FocusProvider, type Area } from '@/layout/ui'
import { useDockviewThemeVars } from '@/layout/useDockviewTheme'
import { tabComponents, WorkspaceTab } from '@/layout/WorkspaceTab'
import { useSession } from '@/session/session'
import { panelComponents } from '@/workspace/registry'
import {
  applyDefaultLayout,
  pinSections,
  restoreLayout,
  saveLayout,
  scheduleSaveLayout,
  showConfiguration,
  showDesk,
} from '@/workspace/layout'

interface AppShellProps {
  dark: boolean
  onToggleTheme: () => void
}

export function AppShell({ dark, onToggleTheme }: AppShellProps) {
  const apiRef = useRef<DockviewApi | null>(null)
  const subsRef = useRef<Array<{ dispose: () => void }>>([])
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
              onClose={() => props.containerApi.getPanel(props.api.id)?.api.close()}
            >
              <Component {...props} />
            </PanelErrorBoundary>
          ),
        ]),
      ),
    [],
  )

  useEffect(
    () => () => {
      subsRef.current.forEach((sub) => sub.dispose())
      subsRef.current = []
    },
    [],
  )

  const syncArea = useCallback((api: DockviewApi) => {
    setArea(api.activePanel?.id === 'desk' ? 'desk' : 'config')
  }, [])

  const handleReady = (event: DockviewReadyEvent) => {
    apiRef.current = event.api
    if (event.api.panels.length === 0) {
      restoreLayout(event.api)
      saveLayout(event.api)
    }
    pinSections(event.api)
    subsRef.current.forEach((sub) => sub.dispose())
    subsRef.current = [
      event.api.onDidLayoutChange(() => scheduleSaveLayout(event.api)),
      event.api.onDidActivePanelChange(() => syncArea(event.api)),
    ]
    syncArea(event.api)
  }

  const focus = useCallback(
    (next: Area) => {
      const api = apiRef.current
      if (!api) return
      if (next === 'desk') showDesk(api)
      else showConfiguration(api)
      syncArea(api)
    },
    [syncArea],
  )

  useEffect(() => {
    if (workspace.changes.length === 0) return
    const onLeave = (event: BeforeUnloadEvent) => {
      event.preventDefault()
    }
    window.addEventListener('beforeunload', onLeave)
    return () => window.removeEventListener('beforeunload', onLeave)
  }, [workspace.changes.length])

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

  const roleLabel =
    workspace.mode === 'example' ? 'Datos de ejemplo' : user?.role === 'operador' ? 'Operador' : 'Lectura'

  return (
    <FocusProvider focus={focus}>
      <div className="workspace" data-app-theme={dark ? 'dark' : 'light'} style={themeVars}>
        <Layout style={{ height: '100%', background: 'transparent' }}>
          <Layout.Header className="title-bar">
            <Typography.Text strong>Revisiones</Typography.Text>
            <Segmented
              value={area}
              onChange={(next) => focus(next as Area)}
              options={[
                { label: 'Configuración', value: 'config' },
                { label: 'Panel de control', value: 'desk' },
              ]}
            />
            <Flex gap={8} align="center" style={{ marginInlineStart: 'auto' }}>
              <Dropdown
                menu={{
                  items: [
                    {
                      key: 'reset',
                      label: 'Restablecer disposición',
                      onClick: () => {
                        const api = apiRef.current
                        if (!api) return
                        applyDefaultLayout(api)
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
            <DockviewReact
              theme={dockviewTheme}
              components={components}
              tabComponents={tabComponents}
              defaultTabComponent={WorkspaceTab}
              onReady={handleReady}
            />
          </Layout.Content>
          <footer className="status-bar">
            <span>{workspace.mode === 'example' ? 'Ejemplo, sin servidor' : 'Conectado'}</span>
            <span>
              {workspace.document === null ? 'Sin revisión' : `Revisión ${workspace.document.revision}`}
            </span>
            <span aria-live="polite">
              {workspace.changes.length === 0
                ? 'Nada pendiente'
                : `${workspace.changes.length} sin publicar`}
            </span>
            <span>{roleLabel}</span>
          </footer>
        </Layout>
      </div>
    </FocusProvider>
  )
}

export function ShellSkeleton() {
  return (
    <div className="workspace" style={{ padding: 16 }} aria-busy="true">
      <Skeleton.Input active style={{ width: 280, marginBottom: 16 }} />
      <Skeleton active paragraph={{ rows: 8 }} />
    </div>
  )
}
