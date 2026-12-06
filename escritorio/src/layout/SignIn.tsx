import { useEffect, useState, type FormEvent } from 'react'
import { Alert, Button, Form, Input, Typography } from 'antd'

import { api, ApiError } from '@/api/client'
import { useSession } from '@/session/session'

export function SignIn({ onExample }: { onExample: () => void }) {
  const { signIn, signUp, error: sessionError } = useSession()
  const [mode, setMode] = useState<'loading' | 'setup' | 'login'>('loading')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [repeat, setRepeat] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [sending, setSending] = useState(false)
  const creating = mode === 'setup'
  const mismatch = creating && repeat !== '' && repeat !== password
  const ready =
    username.trim() !== '' && password !== '' && (!creating || (repeat === password && password.length >= 10))

  useEffect(() => {
    let alive = true
    void api.get<{ required: boolean }>('/api/setup').then(
      (body) => {
        if (alive) setMode(body.required ? 'setup' : 'login')
      },
      () => {
        if (alive) setMode('login')
      },
    )
    return () => {
      alive = false
    }
  }, [])

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!ready || sending || mismatch) return
    setSending(true)
    setError(null)
    try {
      if (creating) await signUp(username.trim(), password)
      else await signIn(username.trim(), password)
      setPassword('')
      setRepeat('')
    } catch (caught) {
      if (caught instanceof ApiError && creating && caught.status === 409) {
        setError('Ya hay un usuario. Entra con esa cuenta.')
        setMode('login')
        return
      }
      setError(
        caught instanceof ApiError && caught.status === 401
          ? 'El usuario o la contraseña no valen.'
          : caught instanceof ApiError && caught.status === 400
            ? 'Revisa el nombre y la contraseña.'
            : 'No se pudo entrar. Revisa que el servicio esté levantado.',
      )
    } finally {
      setSending(false)
    }
  }

  const shown = mismatch ? 'Las contraseñas no coinciden.' : (error ?? sessionError)

  return (
    <div className="sign-in">
      <form className="sign-in__card" onSubmit={(event) => void submit(event)}>
        <Typography.Title level={4} style={{ marginTop: 0 }}>
          Revisiones
        </Typography.Title>
        <Typography.Paragraph type="secondary">
          {creating
            ? 'No hay ninguna cuenta. Este usuario será operador.'
            : 'Nombre y contraseña. La sesión queda en una cookie y no vuelve a mostrarse.'}
        </Typography.Paragraph>
        {mode === 'loading' ? null : (
          <Form component="div" layout="vertical">
            <Form.Item label="Usuario" htmlFor="session-user" style={{ marginBottom: 12 }}>
              <Input
                id="session-user"
                autoFocus
                autoComplete="username"
                value={username}
                onChange={(event) => setUsername(event.target.value)}
              />
            </Form.Item>
            <Form.Item label="Contraseña" htmlFor="session-password" style={{ marginBottom: 12 }}>
              <Input.Password
                id="session-password"
                autoComplete={creating ? 'new-password' : 'current-password'}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
              />
            </Form.Item>
            {creating ? (
              <Form.Item label="Repetir contraseña" htmlFor="session-repeat" style={{ marginBottom: 12 }}>
                <Input.Password
                  id="session-repeat"
                  autoComplete="new-password"
                  value={repeat}
                  onChange={(event) => setRepeat(event.target.value)}
                />
              </Form.Item>
            ) : null}
          </Form>
        )}
        {shown !== null ? <Alert type="error" showIcon title={shown} style={{ marginBottom: 12 }} /> : null}
        <div className="sign-in__actions">
          <Button
            type="primary"
            htmlType="submit"
            loading={sending}
            disabled={mode === 'loading' || !ready}
          >
            {creating ? 'Crear y entrar' : 'Entrar'}
          </Button>
          <Button type="link" onClick={onExample}>
            Abrir con datos de ejemplo
          </Button>
        </div>
      </form>
    </div>
  )
}
