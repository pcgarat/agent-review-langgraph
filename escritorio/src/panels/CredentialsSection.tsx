import { useCallback, useEffect, useState, type ReactNode } from 'react'
import { App, Button, Input, Tag } from 'antd'

import { api, ApiError } from '@/api/client'
import type { DeploymentView } from '@/api/types'
import { useWorkspace } from '@/config/workspace'
import { useSession } from '@/session/session'

interface ClaudeState {
  active: boolean
}

interface TwgState {
  override: boolean
}

const EXAMPLE_CLAUDE: ClaudeState = { active: true }
const EXAMPLE_TWG: TwgState = { override: false }

export function twgLabel(override: boolean, configured: boolean): string {
  if (override) return 'Sustituido desde el escritorio'
  if (configured) return 'El del arranque'
  return 'Sin configurar'
}

export function showTwg(provider: string | undefined): boolean {
  return provider !== 'github'
}

export function CredentialsSection() {
  const example = useWorkspace().mode === 'example'
  const deployment = useWorkspace().document?.deployment
  const { isOperador } = useSession()
  const [claude, setClaude] = useState<ClaudeState | null>(example ? EXAMPLE_CLAUDE : null)
  const [twg, setTwg] = useState<TwgState | null>(example ? EXAMPLE_TWG : null)

  const load = useCallback(async () => {
    if (example) return
    const [session, credential] = await Promise.all([
      api.get<ClaudeState>('/api/claude/session').catch(() => ({ active: false })),
      api.get<TwgState>('/api/credentials/twg').catch(() => ({ override: false })),
    ])
    setClaude(session)
    setTwg(credential)
  }, [example])

  useEffect(() => {
    void load()
  }, [load])

  return (
    <CredentialsBody
      example={example}
      isOperador={isOperador}
      claude={claude}
      twg={twg}
      deployment={deployment}
      onSaved={() => void load()}
    />
  )
}

export function CredentialsBody({
  example,
  isOperador,
  claude,
  twg,
  deployment,
  onSaved,
}: {
  example: boolean
  isOperador: boolean
  claude: ClaudeState | null
  twg: TwgState | null
  deployment: DeploymentView | undefined
  onSaved: () => void
}) {
  const { message } = App.useApp()
  const [claudeToken, setClaudeToken] = useState('')
  const [twgToken, setTwgToken] = useState('')
  const [busy, setBusy] = useState<'claude' | 'twg' | 'clear' | null>(null)
  const provider = deploymentValue(deployment, 'vcs_provider')
  const configured = deploymentFlag(deployment, 'twg_bbc_token')

  async function saveClaude() {
    if (example) {
      message.info('En el ejemplo no se guarda.')
      return
    }
    setBusy('claude')
    try {
      await api.post('/api/claude/session', { token: claudeToken.trim() })
      setClaudeToken('')
      message.success('Sesión guardada.')
      onSaved()
    } catch (caught) {
      message.error(failure(caught, 'No se pudo guardar la sesión.'))
    } finally {
      setBusy(null)
    }
  }

  async function saveTwg() {
    if (example) {
      message.info('En el ejemplo no se guarda.')
      return
    }
    setBusy('twg')
    try {
      await api.post('/api/credentials/twg', { token: twgToken.trim() })
      setTwgToken('')
      message.success('Token guardado. La siguiente llamada lo usa.')
      onSaved()
    } catch (caught) {
      message.error(failure(caught, 'No se pudo guardar el token.'))
    } finally {
      setBusy(null)
    }
  }

  async function clearTwg() {
    if (example) {
      message.info('En el ejemplo no se guarda.')
      return
    }
    setBusy('clear')
    try {
      await api.del('/api/credentials/twg')
      message.success('Vuelve a valer el token del arranque.')
      onSaved()
    } catch (caught) {
      message.error(failure(caught, 'No se pudo retirar el token.'))
    } finally {
      setBusy(null)
    }
  }

  return (
    <>
      <CredentialRow
        name="claude-session"
        label="Sesión de Claude"
        help="Se prueba con una llamada real antes de guardarla. Guardada quiere decir que el fichero sigue, no que el token valga."
        status={claude === null ? '…' : claude.active ? 'Guardada' : 'Sin sesión'}
        tone={claude?.active ? 'success' : 'default'}
      >
        {isOperador ? (
          <CredentialForm
            id="claude-token"
            value={claudeToken}
            busy={busy === 'claude'}
            onChange={setClaudeToken}
            onSubmit={() => void saveClaude()}
          />
        ) : null}
      </CredentialRow>
      {showTwg(provider) ? (
        <CredentialRow
          name="twg-bbc"
          label="Token de Bitbucket"
          help="Si Bitbucket lo acepta, la siguiente llamada a twg y el siguiente fetch lo usan. Mientras este fichero exista, gana al del arranque."
          status={twg === null ? '…' : twgLabel(twg.override, configured)}
          tone={twg?.override ? 'success' : configured ? 'default' : 'warning'}
        >
          {isOperador ? (
            <>
              <CredentialForm
                id="twg-token"
                value={twgToken}
                busy={busy === 'twg'}
                onChange={setTwgToken}
                onSubmit={() => void saveTwg()}
              />
              <Button
                onClick={() => void clearTwg()}
                loading={busy === 'clear'}
                disabled={busy !== null && busy !== 'clear'}
              >
                Volver al del arranque
              </Button>
            </>
          ) : null}
        </CredentialRow>
      ) : null}
    </>
  )
}

function CredentialRow({
  name,
  label,
  help,
  status,
  tone,
  children,
}: {
  name: string
  label: string
  help: string
  status: string
  tone: 'success' | 'default' | 'warning'
  children: ReactNode
}) {
  const labelId = `${name}-label`
  const helpId = `${name}-help`
  return (
    <article className="setting-row" data-testid={`credential-${name}`} aria-labelledby={labelId} aria-describedby={helpId}>
      <div className="setting-row__name">
        <span id={labelId} className="setting-row__label">
          {label}
        </span>
      </div>
      <div className="setting-row__control">
        <Tag color={tone}>{status}</Tag>
        {children}
      </div>
      <p id={helpId} className="setting-row__help">
        {help}
      </p>
    </article>
  )
}

function CredentialForm({
  id,
  value,
  busy,
  onChange,
  onSubmit,
}: {
  id: string
  value: string
  busy: boolean
  onChange: (value: string) => void
  onSubmit: () => void
}) {
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        onSubmit()
      }}
    >
      <Input.Password
        id={id}
        value={value}
        autoComplete="new-password"
        visibilityToggle={false}
        onChange={(event) => onChange(event.target.value)}
        placeholder="Pegar el token nuevo"
      />
      <Button htmlType="submit" type="primary" loading={busy} disabled={value.trim() === ''}>
        Guardar
      </Button>
    </form>
  )
}

function deploymentValue(view: DeploymentView | undefined, name: string): string | undefined {
  const item = view?.items.find((entry) => entry.name === name)
  return item?.value
}

function deploymentFlag(view: DeploymentView | undefined, name: string): boolean {
  const item = view?.items.find((entry) => entry.name === name)
  return item?.configured === true
}

function failure(caught: unknown, fallback: string): string {
  if (caught instanceof ApiError) {
    const body = caught.detail
    if (typeof body === 'object' && body !== null && 'detail' in body) {
      const detail = body.detail
      if (typeof detail === 'string' && detail.trim() !== '') return detail
    }
  }
  return fallback
}
