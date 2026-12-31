import { useCallback, useEffect, useState } from 'react'
import { Alert, App, Button, Flex, Input, Skeleton, Tag, Typography } from 'antd'

import { api, failure } from '@/api/client'
import type { StackEnv, StackField } from '@/api/types'
import { useWorkspace } from '@/config/workspace'
import { SecretTail } from '@/panels/SecretTail'
import { refreshPending } from '@/restart/pending'
import { launchStack } from '@/stackLog/launch'
import { useSession } from '@/session/session'

export type { StackEnv, StackField } from '@/api/types'

/** La sección de un campo. Sin `section`, Arranque. */
export function fieldSection(field: StackField): 'arranque' | 'repositorio' {
  return field.section ?? 'arranque'
}

export const EXAMPLE_STACK_ENV: StackEnv = {
  fields: [
    {
      name: 'VCS_PROVIDER',
      title: 'Proveedor',
      help: 'Bitbucket (twg) o GitHub.',
      section: 'repositorio',
      generated: false,
      secret: false,
      set: true,
      value: 'twg',
      choices: ['twg', 'github'],
    },
    {
      name: 'TWG_BBC_TOKEN',
      title: 'Token de Bitbucket',
      help: 'API token de twg.',
      section: 'repositorio',
      generated: false,
      secret: true,
      set: false,
    },
    {
      name: 'GITHUB_TOKEN',
      title: 'Token de GitHub',
      help: 'PAT fine-grained.',
      section: 'repositorio',
      generated: false,
      secret: true,
      set: false,
    },
    {
      name: 'LLM_API_KEY',
      title: 'Clave del modelo',
      help: 'La que referencia el registro de modelos.',
      generated: false,
      secret: true,
      set: false,
    },
    {
      name: 'ANALYST_GITHUB_TOKEN',
      title: 'Token de GitHub del analista',
      help: 'PAT fine-grained de este repo.',
      generated: false,
      secret: true,
      set: true,
      tail: 'x7Qf',
    },
    {
      name: 'CLAUDE_RUNNER_TOKEN',
      title: 'Bearer del runner',
      help: 'Se genera si falta.',
      generated: true,
      secret: true,
      set: true,
      tail: 'k9Zd',
    },
  ],
}

export function StackSection({ onLaunch }: { onLaunch?: () => void } = {}) {
  const EXAMPLE = EXAMPLE_STACK_ENV
  const example = useWorkspace().mode === 'example'
  const { isOperador } = useSession()
  const { message, modal } = App.useApp()
  const [env, setEnv] = useState<StackEnv | null>(example ? EXAMPLE : null)
  const [draft, setDraft] = useState<Record<string, string>>({})
  const [loading, setLoading] = useState(!example)
  const [busy, setBusy] = useState<'save' | 'up' | null>(null)

  const load = useCallback(async () => {
    if (example) return
    try {
      setEnv(await api.get<StackEnv>('/api/stack/env'))
    } catch {
      setEnv(null)
    } finally {
      setLoading(false)
    }
  }, [example])

  useEffect(() => {
    void load()
  }, [load])

  const save = useCallback(async () => {
    if (example) {
      message.info('En el ejemplo no se guarda.')
      return
    }
    const values = Object.fromEntries(
      Object.entries(draft).filter(([, value]) => value.trim() !== ''),
    )
    if (Object.keys(values).length === 0) {
      message.info('No hay nada nuevo que guardar.')
      return
    }
    setBusy('save')
    try {
      setEnv(await api.post<StackEnv>('/api/stack/env', { values }))
      setDraft({})
      message.success('Guardado. Arrancar el resto usa estos valores.')
      void refreshPending()
    } catch (caught) {
      message.error(failure(caught, 'No se pudo guardar.'))
    } finally {
      setBusy(null)
    }
  }, [draft, example, message])

  const launch = useCallback(async () => {
    setBusy('up')
    try {
      const outcome = await launchStack(onLaunch)
      if (outcome === 'ok') message.success('El resto se está arrancando.')
      else if (outcome === 'busy') message.warning('Ya hay un arranque en curso. El log lo enseña.')
      else message.error('No se pudo arrancar el resto. El detalle está en el log.')
    } finally {
      void refreshPending()
      setBusy(null)
    }
  }, [message, onLaunch])

  const start = useCallback(() => {
    modal.confirm({
      title: 'Arrancar el resto',
      content: 'Levanta API, workers, sandbox, Claude, el gateway y Teams con lo guardado.',
      okText: 'Arrancar',
      cancelText: 'Cancelar',
      // Sin esperar: el modal se cierra y el log de debajo se puede usar
      // mientras dura el arranque (hasta 330 s).
      onOk: () => {
        if (example) {
          message.info('En el ejemplo no se arranca.')
          return
        }
        void launch()
      },
    })
  }, [example, launch, message, modal])

  if (loading) {
    return <Skeleton active title paragraph={{ rows: 4 }} />
  }

  if (env === null) {
    return (
      <Alert
        type="warning"
        showIcon
        title="No se pudo leer el entorno del stack"
        description="El escritorio necesita el fichero que crea make up."
      />
    )
  }

  return (
    <div className="servers">
      <Flex className="servers__bar" align="center" gap={8} wrap>
        <Typography.Text type="secondary">
          Un campo vacío no cambia lo guardado. Los bearers se generan si faltan, y también puedes poner el tuyo.
        </Typography.Text>
        <Button onClick={() => void save()} loading={busy === 'save'} disabled={!isOperador || busy === 'up'}>
          Guardar
        </Button>
        <Button type="primary" onClick={start} loading={busy === 'up'} disabled={!isOperador || busy === 'save'}>
          Arrancar el resto
        </Button>
      </Flex>
      {env.fields.filter((field) => fieldSection(field) === 'arranque').map((field) => (
        <article key={field.name} className="setting-row" data-testid={`stack-${field.name}`}>
          <div className="setting-row__name">
            <span className="setting-row__label">{field.title}</span>
            <Typography.Text className="setting-row__key" code>
              {field.name}
            </Typography.Text>
          </div>
          <div className="setting-row__control">
            <Flex align="center" gap={8} wrap>
              <Tag color={field.set ? 'success' : 'default'}>
                {field.set ? 'Puesto' : field.generated ? 'Se generará' : 'Vacío'}
              </Tag>
              <SecretTail tail={field.tail} />
              <Input.Password
                aria-label={field.title}
                autoComplete="new-password"
                value={draft[field.name] ?? ''}
                disabled={!isOperador}
                placeholder={
                  field.set ? 'Dejar en blanco conserva el valor' : field.generated ? 'En blanco se genera' : 'Sin configurar'
                }
                onChange={(event) =>
                  setDraft((current) => ({ ...current, [field.name]: event.target.value }))
                }
                style={{ maxWidth: 360 }}
                visibilityToggle
              />
            </Flex>
          </div>
          <p className="setting-row__help">{field.help}</p>
        </article>
      ))}
    </div>
  )
}
