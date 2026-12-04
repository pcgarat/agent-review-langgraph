import React from 'react';
import { createRoot } from 'react-dom/client';
import { App as AntApp, ConfigProvider, theme as antdTheme } from 'antd';
import esES from 'antd/locale/es_ES';
import 'dockview-react/dist/styles/dockview.css';
import './styles/global.css';
import { WorkspaceShell } from './layout/WorkspaceShell';

function Root() {
  const [dark, setDark] = React.useState(() =>
    window.matchMedia?.('(prefers-color-scheme: dark)').matches ?? true,
  );

  return (
    <ConfigProvider
      locale={esES}
      theme={{
        algorithm: dark ? antdTheme.darkAlgorithm : antdTheme.defaultAlgorithm,
        token: { colorPrimary: '#2563eb', borderRadius: 8 },
        // Publica --ant-* en :root. Sin esto, dockview-theme.css no puede leerlas
        // porque antd las deja dentro de una clase con hash.
        cssVar: { key: 'root' },
        hashed: false,
      }}
    >
      <AntApp>
        <WorkspaceShell dark={dark} onToggleTheme={() => setDark((v) => !v)} />
      </AntApp>
    </ConfigProvider>
  );
}

createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <Root />
  </React.StrictMode>,
);
