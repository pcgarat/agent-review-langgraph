import { act, renderHook } from '@testing-library/react'
import { afterEach } from 'vitest'

import {
  clearReviewSession,
  publishReviewSession,
  useReviewSession,
  type ReviewSessionDetail,
} from '@/panels/desk/reviewSession'

const detail: ReviewSessionDetail = {
  trace: { state: 'completed', nodes: [{ name: 'scope', summary: { files: 1, ignored: 0 } }], next: [] },
}

afterEach(() => {
  clearReviewSession()
})

describe('sesión de la review', () => {
  it('useReviewSession lee lo publicado y queda vacía al limpiar', () => {
    const { result } = renderHook(() => useReviewSession())
    expect(result.current).toBeNull()
    act(() => {
      publishReviewSession({ reviewKey: 'acme/widget:1:abc', detail })
    })
    expect(result.current).toEqual({ reviewKey: 'acme/widget:1:abc', detail })
    act(() => {
      clearReviewSession()
    })
    expect(result.current).toBeNull()
  })
})
