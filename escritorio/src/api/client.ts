/**
 * La sesión es una cookie `HttpOnly` del mismo origen. Un comando lleva
 * `Content-Type: application/json`; sin eso el servidor rechaza la cookie.
 */

export class ApiError extends Error {
  readonly status: number
  readonly detail: unknown

  constructor(status: number, detail: unknown) {
    super(typeof detail === 'string' ? detail : `HTTP ${status}`)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

async function parse(response: Response): Promise<unknown> {
  if (response.status === 204) return null
  const text = await response.text()
  if (!text) return null
  try {
    return JSON.parse(text) as unknown
  } catch {
    return text
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(path, {
    ...init,
    credentials: 'same-origin',
    headers: {
      Accept: 'application/json',
      ...(init.body === undefined ? {} : { 'Content-Type': 'application/json' }),
      ...init.headers,
    },
  })
  const body = await parse(response)
  if (!response.ok) throw new ApiError(response.status, body ?? response.statusText)
  return body as T
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, {
      method: 'POST',
      body: body === undefined ? '' : JSON.stringify(body),
    }),
  del: <T>(path: string) => request<T>(path, { method: 'DELETE', body: '{}' }),
}

/** El motivo que da el servidor, o el texto de reserva. */
export function failure(caught: unknown, fallback: string): string {
  if (caught instanceof ApiError) {
    const body = caught.detail
    if (typeof body === 'object' && body !== null && 'detail' in body) {
      const detail = body.detail
      if (typeof detail === 'string' && detail.trim() !== '') return detail
    }
  }
  return fallback
}
