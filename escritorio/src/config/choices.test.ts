import { engineChoices, fileModel, shownRoleModel, withCurrent, withShownModel } from '@/config/choices'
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
    expect(options?.find((option) => option.value === 'llm')?.label).toBe('Revisores del grafo')
  })

  it('un modelo de rol lista los anunciados, sin el del fichero ni apagado', () => {
    const row = rows.find((item) => item.name === 'llm_model_security')!
    const options = engineChoices(row, exampleDocument.engines)
    expect(options?.map((option) => option.value)).toEqual(['deepseek-v4-flash', 'glm5.3-flash'])
    expect(options?.some((option) => option.label.includes('fichero'))).toBe(false)
  })

  it('el modelo que se ve es el del dial, o el del fichero si el dial está vacío', () => {
    expect(shownRoleModel('', 'deepseek-v4-flash')).toBe('deepseek-v4-flash')
    expect(shownRoleModel('glm5.3-flash', 'deepseek-v4-flash')).toBe('glm5.3-flash')
    expect(shownRoleModel('off', 'deepseek-v4-flash')).toBeNull()
    expect(shownRoleModel('', null)).toBeNull()
    expect(fileModel('security', exampleDocument.engines)).toBe('deepseek-v4-flash')
    expect(fileModel('arch', exampleDocument.engines)).toBeNull()
  })

  it('añade el modelo efectivo si el anuncio ya no lo trae', () => {
    expect(withShownModel([{ value: 'deepseek-v4-flash', label: 'deepseek-v4-flash' }], 'glm5.3-flash')).toEqual([
      { value: 'glm5.3-flash', label: 'glm5.3-flash' },
      { value: 'deepseek-v4-flash', label: 'deepseek-v4-flash' },
    ])
    expect(withShownModel([{ value: 'deepseek-v4-flash', label: 'deepseek-v4-flash' }], null)).toEqual([
      { value: 'deepseek-v4-flash', label: 'deepseek-v4-flash' },
    ])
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
