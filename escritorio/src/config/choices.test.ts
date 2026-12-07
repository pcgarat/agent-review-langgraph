import { engineChoices, shownRoleModel, withCurrent, withShownModel } from '@/config/choices'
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

  it('un modelo de rol ofrece un solo apagado, el registro y lo que solo anuncia el worker', () => {
    const row = rows.find((item) => item.name === 'llm_model_security')!
    const options = engineChoices(row, exampleDocument.engines, exampleDocument.initial.models_registry)
    expect(options?.map((option) => option.value)).toEqual([
      'off',
      'deepseek-v4-flash',
      'sin-ventana',
      'glm5.3-flash',
    ])
    expect(options?.filter((option) => option.value === '' || option.value === 'off')).toEqual([
      { value: 'off', label: 'No corre' },
    ])
  })

  it('sin anuncio del worker siguen los modelos de chat del registro', () => {
    const row = rows.find((item) => item.name === 'llm_model_security')!
    const registry = {
      version: 1,
      providers: {},
      models: {
        'modelo-chat': { kind: 'chat' },
        'modelo-embed': { kind: 'embedding' },
      },
    }
    const options = engineChoices(row, null, registry)
    expect(options?.map((option) => option.value)).toEqual(['off', 'modelo-chat'])
  })

  it('un dial vacío no corre', () => {
    expect(shownRoleModel('')).toBeNull()
    expect(shownRoleModel('glm5.3-flash')).toBe('glm5.3-flash')
    expect(shownRoleModel('off')).toBeNull()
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
