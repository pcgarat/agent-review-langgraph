import { useEffect, useMemo, useRef, useState } from 'react';
import {
  App as AntApp,
  Button,
  Empty,
  Flex,
  Layout,
  Space,
  Tooltip,
  Typography,
} from 'antd';
import {
  BorderOutlined,
  MoonOutlined,
  ReloadOutlined,
  SunOutlined,
} from '@ant-design/icons';
import {
  DockviewReact,
  type DockviewApi,
  type DockviewReadyEvent,
  type IDockviewPanelProps,
  themeAbyss,
  themeLight,
} from 'dockview-react';
import { panelComponents } from '../workspace/panelRegistry';
import { applyDefaultLayout, restoreLayout, saveLayout, scheduleSaveLayout } from '../workspace/layout';
import { openOrActivate } from '../workspace/commands';
import './dockview-theme.css';
import { useDockviewThemeVars } from './useDockviewTheme';
import { tabComponents, WorkspaceTab } from './WorkspaceTab';
import { PanelErrorBoundary } from './PanelErrorBoundary';

const watermark = () => (
  <Flex align="center" justify="center" style={{ height: '100%' }}>
    <Empty description="Arrastra un panel aquí o abre uno desde la barra superior" />
  </Flex>
);

interface WorkspaceShellProps {
  dark: boolean;
  onToggleTheme: () => void;
}

export function WorkspaceShell({ dark, onToggleTheme }: WorkspaceShellProps) {
  const apiRef = useRef<DockviewApi | null>(null);
  const subsRef = useRef<Array<{ dispose: () => void }>>([]);
  const [panelCount, setPanelCount] = useState(0);
  const themeVars = useDockviewThemeVars(dark);
  const { message } = AntApp.useApp();

  const dockviewTheme = useMemo(
    () => ({
      ...(dark ? themeAbyss : themeLight),
      name: 'app',
      className: `dockview-theme-${dark ? 'abyss' : 'light'}`,
      colorScheme: dark ? ('dark' as const) : ('light' as const),
      tabAnimation: 'smooth' as const,
    }),
    [dark],
  );

  // Envuelve cada panel: un error de un panel no debe tumbar el workspace.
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
  );

  useEffect(() => () => {
    subsRef.current.forEach((sub) => sub.dispose());
    subsRef.current = [];
  }, []);

  const handleReady = (event: DockviewReadyEvent) => {
    apiRef.current = event.api;
    // StrictMode monta dos veces en desarrollo: evita duplicar paneles.
    if (event.api.panels.length > 0) return;

    restoreLayout(event.api);
    setPanelCount(event.api.panels.length);
    saveLayout(event.api);

    subsRef.current.forEach((sub) => sub.dispose());
    subsRef.current = [
      event.api.onDidLayoutChange(() => scheduleSaveLayout(event.api)),
      event.api.onDidAddPanel(() => setPanelCount(event.api.panels.length)),
      event.api.onDidRemovePanel(() => setPanelCount(event.api.panels.length)),
    ];
  };

  const openDocument = () => {
    const api = apiRef.current;
    if (!api) return;
    const id = `editor:doc-${Date.now()}`;
    openOrActivate(api, {
      id,
      component: 'editor',
      title: 'Nuevo documento',
      tabComponent: 'workspaceTab',
      params: { fileId: id, label: 'Nuevo documento' },
    });
  };

  const openContainers = () => {
    const api = apiRef.current;
    if (!api) return;
    openOrActivate(api, {
      id: 'table:containers',
      component: 'table',
      title: 'Contenedores',
      tabComponent: 'workspaceTab',
      params: { resource: 'containers' },
      position: { direction: 'right' },
    });
  };

  const resetLayout = () => {
    const api = apiRef.current;
    if (!api) return;
    applyDefaultLayout(api);
    message.success('Layout restablecido');
  };

  return (
    <div className="workspace" data-app-theme={dark ? 'dark' : 'light'} style={themeVars}>
      <Layout style={{ height: '100%' }}>
        <Layout.Header
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: 12,
            paddingInline: 16,
            background: 'var(--ant-color-bg-container)',
            borderBottom: '1px solid var(--ant-color-border-secondary)',
            height: 48,
            lineHeight: 'normal',
          }}
        >
          <Typography.Text strong>Forge Workspace</Typography.Text>
          <Space size="small">
            <Button size="small" icon={<BorderOutlined />} onClick={openDocument}>
              Nuevo documento
            </Button>
            <Button size="small" onClick={openContainers}>
              Contenedores
            </Button>
            <Tooltip title="Restablecer layout">
              <Button
                size="small"
                icon={<ReloadOutlined />}
                onClick={resetLayout}
                aria-label="Restablecer layout"
              />
            </Tooltip>
            <Tooltip title={dark ? 'Tema claro' : 'Tema oscuro'}>
              <Button
                size="small"
                icon={dark ? <SunOutlined /> : <MoonOutlined />}
                onClick={onToggleTheme}
                aria-label="Cambiar tema"
              />
            </Tooltip>
          </Space>
          <Typography.Text type="secondary" style={{ marginInlineStart: 'auto' }}>
            {panelCount} paneles
          </Typography.Text>
        </Layout.Header>

        <Layout.Content className="workspace__dock" style={{ position: 'relative' }}>
          <DockviewReact
            theme={dockviewTheme}
            components={components}
            tabComponents={tabComponents}
            defaultTabComponent={WorkspaceTab}
            watermarkComponent={watermark}
            onReady={handleReady}
            getTabContextMenuItems={({ panel }) => [
              'close',
              'closeOthers',
              'separator',
              'maximize',
              'float',
              'popout',
              'separator',
              {
                label: 'Copiar id del panel',
                action: () => {
                  void navigator.clipboard.writeText(panel.id);
                  message.success(`Copiado ${panel.id}`);
                },
              },
            ]}
          />
        </Layout.Content>
      </Layout>
    </div>
  );
}
