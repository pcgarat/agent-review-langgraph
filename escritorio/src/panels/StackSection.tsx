import { useCallback, useEffect, useState } from 'react'
import { Alert, App, Button, Flex, Input, Skeleton, Tag, Typography } from 'antd'

import { api, ApiError } from '@/api/client'
import {
  beginLaunch,
  describeStackError,
  endLaunch,
  note,
  pollStackLog,
  showCurrentLaunch,
} from '@/stackLog/store'
import { useWorkspace } from '@/config/workspace'
import { useSession } from '@/session/session'

export interface StackField {
  name: string
  title: string
  help: string
  generated: boolean
  secret: boolean
  set: boolean
}

export interface StackEnv {
  fields: StackField[]
}

const EXAMPLE: StackEnv = {
  fields: [
    {
      name: 'TWG_BBC_TOKEN',
      title: 'Token de Bitbucket',
      help: 'API token de twg.',
      generated: false,
      secret: true,
      set: false,
    },
    {
      name: 'CLAUDE_RUNNER_TOKEN',
      title: 'Bearer del runner',
      help: 'Se genera si falta.',
      generated: true,
      secret: true,
      set: true,
    },
  ],
}

export function StackSection({ onLaunch }: { onLaunch?: () => void } = {}) {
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
    } catch {
      message.error('No se pudo guardar.')
    } finally {
      setBusy(null)
    }
  }, [draft, example, message])

  const launch = useCallback(async () => {
    setBusy('up')
    // `beginLaunch` vacía el log antes de abrir el panel; luego lee qué arranque ocultar.
    const ready = beginLaunch()
    onLaunch?.()
    await ready
    note('Pido el arranque: POST /api/stack/up')
    const started = performance.now()
    const seconds = () => ((performance.now() - started) / 1000).toFixed(1)
    try {
      await api.post('/api/stack/up', {})
      note(`El servidor respondió 200 en ${seconds()} s: perfil arrancado`)
      message.success('El resto se está arrancando.')
    } catch (error) {
      if (error instanceof ApiError && error.status === 409) {
        showCurrentLaunch()
        note('Ya había un arranque en curso: el log enseña ese.', 'error')
        message.warning('Ya hay un arranque en curso. El log lo enseña.')
      } else {
        note(`El arranque falló tras ${seconds()} s. ${describeStackError(error)}`, 'error')
        message.error('No se pudo arrancar el resto. El detalle está en el log.')
      }
    } finally {
      endLaunch()
      void pollStackLog()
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
          Un campo vacío no cambia lo guardado. Los bearers se generan si faltan.
        </Typography.Text>
        <Button onClick={() => void save()} loading={busy === 'save'} disabled={!isOperador || busy === 'up'}>
          Guardar
        </Button>
        <Button type="primary" onClick={start} loading={busy === 'up'} disabled={!isOperador || busy === 'save'}>
          Arrancar el resto
        </Button>
      </Flex>
      {env.fields.map((field) => (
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
                {field.generated ? (field.set ? 'Generado' : 'Se generará') : field.set ? 'Puesto' : 'Vacío'}
              </Tag>
              {field.generated ? null : (
                <Input.Password
                  aria-label={field.title}
                  autoComplete="new-password"
                  value={draft[field.name] ?? ''}
                  disabled={!isOperador}
                  placeholder={field.set ? 'Dejar en blanco conserva el valor' : 'Sin configurar'}
                  onChange={(event) =>
                    setDraft((current) => ({ ...current, [field.name]: event.target.value }))
                  }
                  style={{ maxWidth: 360 }}
                  visibilityToggle
                />
              )}
            </Flex>
          </div>
          <p className="setting-row__help">{field.help}</p>
        </article>
      ))}
    </div>
  )
}
