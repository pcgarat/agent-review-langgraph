import { useCallback, useEffect, useState } from 'react'
import { Alert, App, Button, Card, Flex, Input, Segmented, Skeleton, Tag, Typography } from 'antd'

import { api } from '@/api/client'
import type { StackEnv, StackField } from '@/api/types'
import type { VcsProvider } from '@/config/catalog'
import { useWorkspace } from '@/config/workspace'
import { EXAMPLE_STACK_ENV } from '@/panels/StackSection'
import { refreshPending } from '@/restart/pending'
import { useSession } from '@/session/session'

export const PROVIDER_LABEL: Record<VcsProvider, string> = { twg: 'Bitbucket', github: 'GitHub' }

/** Token que va con cada proveedor (053 D4). */
export const PROVIDER_TOKEN: Record<VcsProvider, string> = {
  twg: 'TWG_BBC_TOKEN',
  github: 'GITHUB_TOKEN',
}

function asProvider(value: string | undefined): VcsProvider | null {
  return value === 'twg' || value === 'github' ? value : null
}

/** Lo guardado en `data/stack.env`. Vacío cuenta como el valor de fábrica, `twg`. */
export function savedProvider(env: StackEnv | null): VcsProvider | null {
  if (env === null) return null
  const field = env.fields.find((item) => item.name === 'VCS_PROVIDER')
  if (field === undefined) return null
  return asProvider(field.value?.trim().toLowerCase()) ?? 'twg'
}

/**
 * Bloque Proveedor de Repositorio (053 D1–D4). Guarda en `data/stack.env`, no
 * publica. Avisa a la ficha del proveedor elegido para que enseñe sus diales.
 */
export function ProviderBlock({
  announced,
  onProvider,
}: {
  announced: VcsProvider | null
  onProvider: (provider: VcsProvider | null) => void
}) {
  const example = useWorkspace().mode === 'example'
  const { isOperador } = useSession()
  const { message } = App.useApp()
  const [env, setEnv] = useState<StackEnv | null>(example ? EXAMPLE_STACK_ENV : null)
  const [loading, setLoading] = useState(!example)
  const [choice, setChoice] = useState<VcsProvider | null>(null)
  const [token, setToken] = useState('')
  const [saving, setSaving] = useState(false)

  useEffect(() => {
    if (example) return
    let alive = true
    api
      .get<StackEnv>('/api/stack/env')
      .then((loaded) => {
        if (alive) setEnv(loaded)
      })
      .catch(() => {
        if (alive) setEnv(null)
      })
      .finally(() => {
        if (alive) setLoading(false)
      })
    return () => {
      alive = false
    }
  }, [example])

  const saved = savedProvider(env)
  const current = choice ?? saved ?? announced ?? 'twg'

  useEffect(() => {
    onProvider(env === null ? null : current)
  }, [current, env, onProvider])

  // Al desmontarse (buscar, cambiar de sección) la ficha vuelve al proveedor
  // anunciado: una elección sin guardar no filtra otras secciones.
  useEffect(() => () => onProvider(null), [onProvider])

  const tokenField: StackField | undefined = env?.fields.find((item) => item.name === PROVIDER_TOKEN[current])

  const save = useCallback(async () => {
    if (example) {
      message.info('En el ejemplo no se guarda.')
      return
    }
    const values: Record<string, string> = {}
    if (current !== saved) values.VCS_PROVIDER = current
    if (token.trim() !== '') values[PROVIDER_TOKEN[current]] = token.trim()
    if (Object.keys(values).length === 0) {
      message.info('No hay nada nuevo que guardar.')
      return
    }
    setSaving(true)
    try {
      setEnv(await api.post<StackEnv>('/api/stack/env', { values }))
      setChoice(null)
      setToken('')
      message.success('Guardado. El panel de cambios dice qué hay que reiniciar.')
      void refreshPending()
    } catch {
      message.error('No se pudo guardar.')
    } finally {
      setSaving(false)
    }
  }, [current, example, message, saved, token])

  if (loading) {
    return <Skeleton active title paragraph={{ rows: 2 }} />
  }

  if (env === null) {
    return (
      <Alert
        type="warning"
        showIcon
        style={{ margin: '12px 0' }}
        title="No se pudo leer data/stack.env"
        description="Sin él no se puede elegir el proveedor. Los diales siguen al que está en marcha."
      />
    )
  }

  const running = announced !== null && saved !== null && announced !== saved
  return (
    <section className="setting-block" aria-labelledby="proveedor-titulo">
      <Typography.Text id="proveedor-titulo" className="setting-group__label">
        Proveedor
      </Typography.Text>
      <Card variant="outlined" className="setting-group" styles={{ body: { padding: 0 } }}>
        <article className="setting-row" data-testid="provider-choice">
          <div className="setting-row__name">
            <span className="setting-row__label">De dónde se lee el repositorio</span>
            <Typography.Text className="setting-row__key" code>
              VCS_PROVIDER
            </Typography.Text>
          </div>
          <div className="setting-row__control">
            <Flex align="center" gap={8} wrap>
              <Segmented
                aria-label="Proveedor"
                value={current}
                disabled={!isOperador || saving}
                onChange={(value) => {
                  setChoice(value as VcsProvider)
                  // El token escrito es del proveedor de antes: no se guarda con la clave del nuevo.
                  setToken('')
                }}
                options={[
                  { label: PROVIDER_LABEL.twg, value: 'twg' },
                  { label: PROVIDER_LABEL.github, value: 'github' },
                ]}
              />
              {running ? <Tag color="warning">En marcha: {PROVIDER_LABEL[announced]}</Tag> : null}
              {choice !== null && choice !== saved ? <Tag>Sin guardar</Tag> : null}
            </Flex>
          </div>
          <p className="setting-row__help">
            Cuenta al volver a crear los contenedores. Los diales de debajo son los del proveedor elegido.
          </p>
        </article>
        {tokenField !== undefined ? (
          <article className="setting-row" data-testid={`provider-${tokenField.name}`}>
            <div className="setting-row__name">
              <span className="setting-row__label">{tokenField.title}</span>
              <Typography.Text className="setting-row__key" code>
                {tokenField.name}
              </Typography.Text>
            </div>
            <div className="setting-row__control">
              <Flex align="center" gap={8} wrap>
                <Tag color={tokenField.set ? 'success' : 'default'}>{tokenField.set ? 'Puesto' : 'Vacío'}</Tag>
                <Input.Password
                  aria-label={tokenField.title}
                  autoComplete="new-password"
                  value={token}
                  disabled={!isOperador || saving}
                  placeholder={tokenField.set ? 'Dejar en blanco conserva el valor' : 'Sin configurar'}
                  onChange={(event) => setToken(event.target.value)}
                  style={{ maxWidth: 360 }}
                  visibilityToggle
                />
              </Flex>
            </div>
            <p className="setting-row__help">{tokenField.help}</p>
          </article>
        ) : null}
        <Flex className="setting-row" align="center" gap={8} wrap>
          <Typography.Text type="secondary" style={{ flex: 1 }}>
            Guardar escribe data/stack.env, no publica. Los diales de debajo se publican aparte.
          </Typography.Text>
          <Button onClick={() => void save()} loading={saving} disabled={!isOperador}>
            Guardar proveedor
          </Button>
        </Flex>
      </Card>
    </section>
  )
}
