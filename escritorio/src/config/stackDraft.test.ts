import { afterEach, describe, expect, it } from 'vitest'

import type { StackEnv } from '@/api/types'
import {
  chooseProvider,
  getStackDraft,
  resetStackDraft,
  restoreStack,
  setProviderToken,
  setStackEnv,
  stackChanges,
  stackEnvVersion,
  stackValues,
} from '@/config/stackDraft'
import { EXAMPLE_STACK_ENV } from '@/panels/StackSection'

/** `EXAMPLE_STACK_ENV` guarda Bitbucket (`twg`); esta variante guarda GitHub. */
const GITHUB_ENV: StackEnv = {
  fields: EXAMPLE_STACK_ENV.fields.map((field) =>
    field.name === 'VCS_PROVIDER' ? { ...field, value: 'github' } : field,
  ),
}

describe('borrador de data/stack.env', () => {
  afterEach(() => resetStackDraft())

  it('el token va con la clave del proveedor elegido, sin espacios', () => {
    setStackEnv(EXAMPLE_STACK_ENV)
    chooseProvider('github')
    setProviderToken('  tok  ')
    expect(stackValues(getStackDraft())).toEqual({ VCS_PROVIDER: 'github', GITHUB_TOKEN: 'tok' })
    expect(stackChanges(getStackDraft()).map((change) => change.name)).toEqual(['VCS_PROVIDER', 'GITHUB_TOKEN'])
  })

  it('sin cambiar de proveedor, el token va con la clave del guardado', () => {
    setStackEnv(EXAMPLE_STACK_ENV)
    setProviderToken('de-bitbucket')
    expect(stackValues(getStackDraft())).toEqual({ TWG_BBC_TOKEN: 'de-bitbucket' })
  })

  it('un token en blanco no es un cambio', () => {
    setStackEnv(EXAMPLE_STACK_ENV)
    setProviderToken('   ')
    expect(stackValues(getStackDraft())).toEqual({})
    expect(stackChanges(getStackDraft())).toEqual([])
  })

  it('sin data/stack.env leído no hay nada que publicar', () => {
    chooseProvider('github')
    setProviderToken('tok')
    expect(stackValues(getStackDraft())).toEqual({})
    expect(stackChanges(getStackDraft())).toEqual([])
  })

  it('deshacer la fila del token conserva la elección de proveedor', () => {
    setStackEnv(EXAMPLE_STACK_ENV)
    chooseProvider('github')
    setProviderToken('tok')
    restoreStack('GITHUB_TOKEN')
    expect(getStackDraft()).toMatchObject({ choice: 'github', token: '' })
  })

  it('deshacer la fila del proveedor deshace también su token', () => {
    setStackEnv(EXAMPLE_STACK_ENV)
    chooseProvider('github')
    setProviderToken('tok')
    restoreStack('VCS_PROVIDER')
    expect(getStackDraft()).toMatchObject({ choice: null, token: '' })
  })

  it('volver al proveedor guardado deshace la elección y vacía el token', () => {
    setStackEnv(EXAMPLE_STACK_ENV)
    chooseProvider('github')
    setProviderToken('tok')
    chooseProvider('twg')
    expect(getStackDraft()).toMatchObject({ choice: null, token: '' })
  })

  it('si otro cambia el proveedor guardado, el token escrito para el anterior se vacía', () => {
    setStackEnv(EXAMPLE_STACK_ENV)
    setProviderToken('de-bitbucket')
    setStackEnv(GITHUB_ENV)
    expect(getStackDraft().token).toBe('')
    expect(stackValues(getStackDraft())).toEqual({})
  })

  it('si lo guardado pasa a ser lo elegido, la elección deja de estar pendiente y el token sigue', () => {
    setStackEnv(EXAMPLE_STACK_ENV)
    chooseProvider('github')
    setProviderToken('tok')
    setStackEnv(GITHUB_ENV)
    expect(getStackDraft()).toMatchObject({ choice: null, token: 'tok' })
    expect(stackValues(getStackDraft())).toEqual({ GITHUB_TOKEN: 'tok' })
  })

  it('una lectura fallida no toca el borrador', () => {
    setStackEnv(EXAMPLE_STACK_ENV)
    chooseProvider('github')
    setProviderToken('tok')
    setStackEnv(null)
    expect(getStackDraft()).toMatchObject({ env: null, choice: 'github', token: 'tok' })
  })

  it('cada escritura de env y cada reset cambian la versión', () => {
    const start = stackEnvVersion()
    setStackEnv(EXAMPLE_STACK_ENV)
    const afterWrite = stackEnvVersion()
    resetStackDraft()
    expect(afterWrite).not.toBe(start)
    expect(stackEnvVersion()).not.toBe(afterWrite)
    expect(getStackDraft()).toEqual({ env: null, choice: null, token: '' })
  })
})
