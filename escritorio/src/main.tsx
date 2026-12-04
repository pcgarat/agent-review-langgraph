import { StrictMode, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { App as AntApp, ConfigProvider, theme as antdTheme } from 'antd'
import esES from 'antd/locale/es_ES'
import 'dockview-react/dist/styles/dockview.css'
import '@/layout/dockview-theme.css'
import '@/styles/global.css'
import { AppShell, ShellSkeleton } from '@/layout/AppShell'
import { SignIn } from '@/layout/SignIn'
import { SessionProvider, useSession } from '@/session/session'
import { WorkspaceProvider } from '@/config/workspace'

const THEME_KEY = 'escritorio.theme'

function readTheme(): boolean {
  const stored = localStorage.getItem(THEME_KEY)
  if (stored === 'dark') return true
  if (stored === 'light') return false
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ?? false
}

function Root() {
  const [dark, setDark] = useState(readTheme)
  const [example, setExample] = useState(
    () => new URLSearchParams(window.location.search).get('ejemplo') === '1',
  )

  const toggleTheme = () => {
    setDark((current) => {
      const next = !current
      localStorage.setItem(THEME_KEY, next ? 'dark' : 'light')
      return next
    })
  }

  return (
    <ConfigProvider
      locale={esES}
      theme={{
        algorithm: dark ? antdTheme.darkAlgorithm : antdTheme.defaultAlgorithm,
        token: { borderRadius: 4 },
        cssVar: { key: 'root' },
        hashed: false,
      }}
    >
      <AntApp>
        <SessionProvider example={example} onLeaveExample={() => setExample(false)}>
          <Gate example={example} dark={dark} onToggleTheme={toggleTheme} onExample={() => setExample(true)} />
        </SessionProvider>
      </AntApp>
    </ConfigProvider>
  )
}

function Gate({
  example,
  dark,
  onToggleTheme,
  onExample,
}: {
  example: boolean
  dark: boolean
  onToggleTheme: () => void
  onExample: () => void
}) {
  const session = useSession()
  if (session.status === 'loading') return <ShellSkeleton />
  if (!example && session.status !== 'authenticated') return <SignIn onExample={onExample} />
  return (
    <WorkspaceProvider mode={example ? 'example' : 'live'}>
      <AppShell dark={dark} onToggleTheme={onToggleTheme} />
    </WorkspaceProvider>
  )
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Root />
  </StrictMode>,
)
