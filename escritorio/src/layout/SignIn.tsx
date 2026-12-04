import { useState, type FormEvent } from 'react'
import { Alert, Button, Form, Input, Typography } from 'antd'

import { ApiError } from '@/api/client'
import { useSession } from '@/session/session'

export function SignIn({ onExample }: { onExample: () => void }) {
  const { signIn, error: sessionError } = useSession()
  const [token, setToken] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [sending, setSending] = useState(false)

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    const value = token.trim()
    if (value === '' || sending) return
    setSending(true)
    setError(null)
    try {
      await signIn(value)
      setToken('')
    } catch (caught) {
      setError(
        caught instanceof ApiError && caught.status === 401
          ? 'Esa clave no vale.'
          : 'No se pudo entrar. Revisa que el servicio esté levantado.',
      )
    } finally {
      setSending(false)
    }
  }

  const shown = error ?? sessionError

  return (
    <div className="sign-in">
      <form className="sign-in__card" onSubmit={(event) => void submit(event)}>
        <Typography.Title level={4} style={{ marginTop: 0 }}>
          Revisiones
        </Typography.Title>
        <Typography.Paragraph type="secondary">
          Pega la clave de sesión del despliegue. Se guarda como cookie y no vuelve a mostrarse.
        </Typography.Paragraph>
        <Form component="div" layout="vertical">
          <Form.Item label="Clave de sesión" htmlFor="session-key" style={{ marginBottom: 12 }}>
            <Input.Password
              id="session-key"
              autoFocus
              autoComplete="current-password"
              value={token}
              onChange={(event) => setToken(event.target.value)}
            />
          </Form.Item>
        </Form>
        {shown !== null ? (
          <Alert type="error" showIcon title={shown} style={{ marginBottom: 12 }} />
        ) : null}
        <div className="sign-in__actions">
          <Button type="primary" htmlType="submit" loading={sending} disabled={token.trim() === ''}>
            Entrar
          </Button>
          <Button type="link" onClick={onExample}>
            Abrir con datos de ejemplo
          </Button>
        </div>
      </form>
    </div>
  )
}
