import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { queryKeys } from '@/api/queryKeys'
import type { ReviewDetail } from '@/api/types/review'

import { REVIEW } from './fixture'
import { useReviewDetail } from './useReviewDetail'

function withState(state: 'completed' | 'paused' | 'in_progress'): ReviewDetail {
  return { ...REVIEW, trace: { ...REVIEW.trace!, state } }
}

/** El callback que el hook deja en el observador, ya con los datos de la ficha. */
function readInterval(
  client: QueryClient,
  reviewKey: string,
): number | false | undefined {
  const query = client.getQueryCache().find({ queryKey: queryKeys.review(reviewKey) })
  const observer = query?.observers[0]
  if (query === undefined || observer === undefined) {
    throw new Error('la ficha no está observada')
  }
  const { refetchInterval } = observer.options
  if (typeof refetchInterval !== 'function') {
    throw new Error('refetchInterval no es el callback de la ficha')
  }
  return refetchInterval(query)
}

function mount(
  detail: ReviewDetail,
  options?: { refetchInterval: number | false },
): number | false | undefined {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  client.setQueryData(queryKeys.review(detail.review_key), detail)
  vi.stubGlobal(
    'fetch',
    vi.fn(() =>
      Promise.resolve(
        new Response(JSON.stringify(detail), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      ),
    ),
  )
  renderHook(() => useReviewDetail(detail.review_key, options), {
    wrapper: ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    ),
  })
  return readInterval(client, detail.review_key)
}

describe('intervalo de la ficha', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('false corta el refetch también en curso o en pausa', () => {
    expect(mount(withState('in_progress'), { refetchInterval: false })).toBe(false)
    expect(mount(withState('paused'), { refetchInterval: false })).toBe(false)
    expect(mount(withState('completed'), { refetchInterval: false })).toBe(false)
  })

  it('sin intervalo, la ficha se refresca cada 2 s solo mientras corre o espera', () => {
    expect(mount(withState('in_progress'))).toBe(2000)
    expect(mount(withState('paused'))).toBe(2000)
    expect(mount(withState('completed'))).toBe(false)
  })

  it('un intervalo positivo es el mínimo con los 2 s de una review en curso', () => {
    expect(mount(withState('in_progress'), { refetchInterval: 5000 })).toBe(2000)
    expect(mount(withState('paused'), { refetchInterval: 1000 })).toBe(1000)
    expect(mount(withState('completed'), { refetchInterval: 5000 })).toBe(5000)
  })
})
