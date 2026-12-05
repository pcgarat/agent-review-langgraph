import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react'

import { api, ApiError } from '@/api/client'
import type { Role, SessionUser } from '@/api/types'

interface SessionValue {
  status: 'loading' | 'anonymous' | 'authenticated'
  user: SessionUser | null
  error: string | null
  isOperador: boolean
  signIn: (username: string, password: string) => Promise<void>
  signUp: (username: string, password: string) => Promise<void>
  signOut: () => Promise<void>
}

const SessionContext = createContext<SessionValue | null>(null)

const EXAMPLE_USER: SessionUser = { user: 'ejemplo', role: 'operador' }

export function SessionProvider({
  example,
  onLeaveExample,
  children,
}: {
  example: boolean
  onLeaveExample: () => void
  children: ReactNode
}) {
  const [status, setStatus] = useState<'loading' | 'anonymous' | 'authenticated'>(
    example ? 'authenticated' : 'loading',
  )
  const [user, setUser] = useState<SessionUser | null>(example ? EXAMPLE_USER : null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let alive = true
    if (example) {
      setUser(EXAMPLE_USER)
      setStatus('authenticated')
      setError(null)
      return () => {
        alive = false
      }
    }
    setStatus('loading')
    setUser(null)
    void api.get<SessionUser>('/api/session').then(
      (next) => {
        if (!alive) return
        setUser(next)
        setStatus('authenticated')
        setError(null)
      },
      (caught: unknown) => {
        if (!alive) return
        setUser(null)
        setStatus('anonymous')
        if (caught instanceof ApiError && caught.status === 401) {
          setError(null)
          return
        }
        setError('No se pudo comprobar la sesión. Revisa que el servicio esté levantado.')
      },
    )
    return () => {
      alive = false
    }
  }, [example])

  const enter = useCallback(async (path: '/api/session' | '/api/setup', username: string, password: string) => {
    const next = await api.post<SessionUser>(path, { username, password })
    setUser(next)
    setStatus('authenticated')
    setError(null)
  }, [])

  const signIn = useCallback(
    async (username: string, password: string) => enter('/api/session', username, password),
    [enter],
  )

  const signUp = useCallback(
    async (username: string, password: string) => enter('/api/setup', username, password),
    [enter],
  )

  const signOut = useCallback(async () => {
    if (example) {
      onLeaveExample()
      return
    }
    await api.del<void>('/api/session')
    setUser(null)
    setStatus('anonymous')
  }, [example, onLeaveExample])

  const value = useMemo<SessionValue>(
    () => ({
      status,
      user,
      error,
      isOperador: user?.role === 'operador',
      signIn,
      signUp,
      signOut,
    }),
    [status, user, error, signIn, signUp, signOut],
  )

  return <SessionContext.Provider value={value}>{children}</SessionContext.Provider>
}

export function useSession(): SessionValue {
  const value = useContext(SessionContext)
  if (value === null) throw new Error('useSession fuera de SessionProvider')
  return value
}

export type { Role }
