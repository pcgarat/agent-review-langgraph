import { engineChoices, withCurrent } from '@/config/choices'
import { rowsFrom } from '@/config/catalog'
import { describeSaveFailure } from '@/config/failures'
import { ApiError } from '@/api/client'
import { exampleDocument } from '@/config/fixture'

const rows = rowsFrom(exampleDocument.initial)

describe('opciones del motor', () => {
  it('desactiva Claude si el worker no lo anuncia', () => {
    const row = rows.find((item) => item.name === 'review_engine')!
    const options = engineChoices(row, null)
    expect(options?.find((option) => option.value === 'claude')?.disabled).toBe(true)
    expect(options?.find((option) => option.value === 'llm')?.label).toBe('Personas del grafo')
  })

  it('conserva un modelo que el anuncio ya no trae', () => {
    const options = withCurrent(
      [{ value: 'deepseek-v4-flash', label: 'deepseek-v4-flash' }],
      'glm5.3-flash',
      '',
    )
    expect(options.map((option) => option.value)).toEqual(['', 'glm5.3-flash', 'deepseek-v4-flash'])
  })
})

describe('fallos al publicar', () => {
  it('distingue una ficha vieja de una revisión pisada', () => {
    const stale = new ApiError(409, { detail: { detail: 'otra versión', stale: true } })
    const race = new ApiError(409, { detail: { detail: 'ocupada', revision: 9 } })
    expect(describeSaveFailure(stale).title).toMatch(/otra versión/)
    expect(describeSaveFailure(race).body).toMatch(/revisión vigente es la 9/)
    expect(describeSaveFailure(stale).reload).toBe(true)
  })
})
