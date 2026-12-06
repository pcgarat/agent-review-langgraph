import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  CAlert,
  CButton,
  CCard,
  CCardBody,
  CCol,
  CContainer,
  CForm,
  CFormInput,
  CFormLabel,
  CRow,
} from '@coreui/react'

import { ApiError } from '@/api/client'
import { createFirstUser, logIn, setupRequired, type SessionUser } from '@/session/session'
import { SESSION_QUERY_KEY } from '@/session/useSessionState'
import { Sygnet } from '@/components/Sygnet'

/**
 * Entrada al panel (043). Si no hay cuentas, crea la primera. Si las hay, entra.
 *
 * La contraseña viaja en el cuerpo del `POST` y el servidor contesta con una
 * cookie `HttpOnly`; no se guarda en localStorage ni en la URL.
 */
export function LoginPage() {
  const [mode, setMode] = useState<'loading' | 'setup' | 'login'>('loading')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [repeat, setRepeat] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [sending, setSending] = useState(false)
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const creating = mode === 'setup'
  const mismatch = creating && repeat !== '' && repeat !== password
  const ready =
    username.trim() !== '' &&
    password !== '' &&
    (!creating || (repeat === password && password.length >= 10))

  useEffect(() => {
    let alive = true
    void setupRequired().then(
      (required) => {
        if (alive) setMode(required ? 'setup' : 'login')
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
      const entered: SessionUser = creating
        ? await createFirstUser(username.trim(), password)
        : await logIn(username.trim(), password)
      setPassword('')
      setRepeat('')
      queryClient.setQueryData(SESSION_QUERY_KEY, entered)
      navigate('/', { replace: true })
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
            : 'No se pudo entrar. Revisa que el panel esté levantado.',
      )
    } finally {
      setSending(false)
    }
  }

  return (
    <div className="bg-body-tertiary min-vh-100 d-flex flex-row align-items-center">
      <CContainer>
        <CRow className="justify-content-center">
          <CCol md={8} lg={6} xl={5}>
            <div className="d-flex flex-column gap-4">
              <div className="d-flex align-items-center justify-content-center gap-2">
                <Sygnet />
                <span className="fs-4 fw-semibold">Agent reviews</span>
              </div>
              <CCard className="p-4">
                <CCardBody className="d-flex flex-column gap-4">
                  <div className="text-center">
                    <h1 className="h5 mb-1">{creating ? 'Crear el primer usuario' : 'Entrar'}</h1>
                    <p className="text-body-secondary small mb-0">
                      {creating
                        ? 'No hay ninguna cuenta. Este usuario será operador.'
                        : 'Nombre y contraseña. La sesión queda en una cookie y no vuelve a mostrarse.'}
                    </p>
                  </div>
                  {mode === 'loading' ? null : (
                    <CForm onSubmit={submit} className="row gy-3">
                      <CCol xs={12}>
                        <CFormLabel htmlFor="panel-user">Usuario</CFormLabel>
                        <CFormInput
                          id="panel-user"
                          autoComplete="username"
                          autoFocus
                          value={username}
                          onChange={(event) => setUsername(event.target.value)}
                        />
                      </CCol>
                      <CCol xs={12}>
                        <CFormLabel htmlFor="panel-password">Contraseña</CFormLabel>
                        <CFormInput
                          id="panel-password"
                          type="password"
                          autoComplete={creating ? 'new-password' : 'current-password'}
                          value={password}
                          onChange={(event) => setPassword(event.target.value)}
                        />
                      </CCol>
                      {creating ? (
                        <CCol xs={12}>
                          <CFormLabel htmlFor="panel-repeat">Repetir contraseña</CFormLabel>
                          <CFormInput
                            id="panel-repeat"
                            type="password"
                            autoComplete="new-password"
                            value={repeat}
                            onChange={(event) => setRepeat(event.target.value)}
                          />
                        </CCol>
                      ) : null}
                      {error !== null || mismatch ? (
                        <CCol xs={12}>
                          <CAlert color="danger" className="py-2 mb-0">
                            {mismatch ? 'Las contraseñas no coinciden.' : error}
                          </CAlert>
                        </CCol>
                      ) : null}
                      <CCol xs={12}>
                        <CButton type="submit" color="primary" className="w-100" disabled={sending || !ready}>
                          {sending ? 'Entrando…' : creating ? 'Crear y entrar' : 'Entrar'}
                        </CButton>
                      </CCol>
                    </CForm>
                  )}
                </CCardBody>
              </CCard>
              <div className="text-center text-body-secondary small">Panel de operación</div>
            </div>
          </CCol>
        </CRow>
      </CContainer>
    </div>
  )
}
