import {
  addModel,
  addProvider,
  apiKeyIssue,
  applyCapDiffs,
  blameRegistryError,
  budgetsOverCeiling,
  capDiffs,
  catalogIdentity,
  chatsWithoutWindow,
  fillEmptyCaps,
  kindOf,
  pairValue,
  pairsOf,
  readRegistry,
  registryText,
  renameModel,
  rolesUsingModel,
  modelsUsingProvider,
  setPairs,
} from '@/config/registryDocument'

const seed = {
  version: 1,
  providers: {
    nan: {
      protocol: 'openai',
      base_url: 'https://api.nan.builders/v1',
      api_key: '${LLM_API_KEY}',
      timeout_s: 60,
      defaults: { temperature: 0, reasoning_effort: 'none' },
    },
  },
  models: {
    'deepseek-v4-flash': {
      provider: 'nan',
      kind: 'chat',
      context_window: 1048576,
      max_output_tokens: 393216,
    },
    'deepseek-v4-flash-revisor': {
      provider: 'nan',
      api_model: 'deepseek-v4-flash',
      kind: 'chat',
    },
    embed: { provider: 'nan', kind: 'embedding' },
  },
}

describe('documento del registro', () => {
  it('conserva protocol, version y los pares, y rechaza bindings', () => {
    const document = readRegistry(JSON.stringify(seed))
    expect(document?.version).toBe(1)
    expect(document?.providers.nan?.protocol).toBe('openai')
    expect(pairsOf(document?.providers.nan ?? {}, 'defaults')).toEqual([
      ['temperature', '0'],
      ['reasoning_effort', 'none'],
    ])
    expect(readRegistry({ bindings: { correctness: 'a' }, providers: {}, models: {} })).toBeNull()
    expect(readRegistry('no es json')).toBeNull()
  })

  it('un par numérico se guarda como número y un cero a la izquierda no', () => {
    expect(pairValue('16384')).toBe(16384)
    expect(pairValue('-1.5')).toBe(-1.5)
    expect(pairValue('01')).toBe('01')
    expect(pairValue('1e2')).toBe('1e2')
    expect(pairValue('')).toBeNull()
    const document = readRegistry(seed)
    expect(document).not.toBeNull()
    const next = setPairs(document!, 'provider', 'nan', 'defaults', [
      ['temperature', '0'],
      ['top_p', '0.2'],
      ['modo', '01'],
    ])
    expect(next).not.toHaveProperty('error')
    if ('error' in next) return
    expect(next.providers.nan?.defaults).toEqual({ temperature: 0, top_p: 0.2, modo: '01' })
  })

  it('rechaza un nombre repetido y una clave de proveedor que no es referencia', () => {
    const document = readRegistry(seed)!
    expect(addProvider(document, 'nan')).toEqual({ error: 'Ya hay un proveedor nan.' })
    expect(addModel(document, 'embed', 'nan')).toEqual({ error: 'Ya hay un modelo embed.' })
    expect(apiKeyIssue('sk-abc')).toBe('Solo una referencia ${VAR}.')
    expect(apiKeyIssue('${LLM_API_KEY}')).toBeNull()
    expect(apiKeyIssue('')).toBeNull()
  })
})

describe('sugerencias y marcas', () => {
  it('rellena solo los vacíos y no toca kind ni un valor declarado', () => {
    const document = readRegistry(seed)!
    const next = fillEmptyCaps(document, {
      'deepseek-v4-flash': { context_window: 1, max_output_tokens: 2 },
      'deepseek-v4-flash-revisor': { context_window: 1000000, max_output_tokens: 384000 },
      embed: { context_window: 8, max_output_tokens: 8 },
    })
    expect(next.models['deepseek-v4-flash']).toEqual(document.models['deepseek-v4-flash'])
    expect(next.models['deepseek-v4-flash-revisor']).toMatchObject({
      context_window: 1000000,
      max_output_tokens: 384000,
      kind: 'chat',
      api_model: 'deepseek-v4-flash',
    })
    expect(kindOf(next.models.embed ?? {})).toBe('embedding')
    expect(next.models.embed).toMatchObject({ context_window: 8, max_output_tokens: 8 })
  })

  it('la diferencia pide confirmación y aplicarla sustituye el declarado', () => {
    const body = seed.models['deepseek-v4-flash']!
    const diffs = capDiffs(body, { context_window: 1000000, max_output_tokens: 393216 })
    expect(diffs).toEqual([{ field: 'context_window', declared: 1048576, suggested: 1000000 }])
    const next = applyCapDiffs(readRegistry(seed)!, 'deepseek-v4-flash', diffs)
    expect(next.models['deepseek-v4-flash']?.context_window).toBe(1000000)
    expect(next.models['deepseek-v4-flash']?.kind).toBe('chat')
  })

  it('cuenta los chat sin ventana, lista los roles y el techo corto', () => {
    const document = readRegistry(seed)!
    expect(chatsWithoutWindow(document)).toEqual(['deepseek-v4-flash-revisor'])
    expect(
      rolesUsingModel('deepseek-v4-flash', { llm_model_security: 'deepseek-v4-flash' }, [
        { id: 'security', title: 'Seguridad', model: 'llm_model_security' },
        { id: 'arch', title: 'Arquitectura', model: 'llm_model_arch' },
      ]),
    ).toEqual([{ id: 'security', title: 'Seguridad', dial: 'llm_model_security' }])
    expect(budgetsOverCeiling(1000, [{ caller: 'corrector', max_tokens: 2048 }])).toEqual([
      { caller: 'corrector', max_tokens: 2048 },
    ])
    expect(budgetsOverCeiling(null, [{ caller: 'corrector', max_tokens: 2048 }])).toEqual([])
  })

  it('renombrar conserva el resto y el 400 señala el campo', () => {
    const renamed = renameModel(readRegistry(seed)!, 'embed', 'vectores')
    expect(renamed).not.toHaveProperty('error')
    if ('error' in renamed) return
    expect(Object.keys(renamed.models)).toEqual([
      'deepseek-v4-flash',
      'deepseek-v4-flash-revisor',
      'vectores',
    ])
    expect(registryText(renamed)).toContain('vectores')
    expect(
      blameRegistryError(
        "el registro de modelos no cumple el contrato: el modelo 'embed' declara reasoning_min_max_tokens=9 por encima de max_output_tokens=4",
      ),
    ).toEqual({ model: 'embed', field: 'reasoning_min_max_tokens' })
    expect(
      blameRegistryError('providers.nan.api_key referencia OTRA, que no es una clave de proveedor'),
    ).toEqual({
      model: undefined,
      provider: 'nan',
      field: 'api_key',
    })
    expect(
      blameRegistryError("el modelo 'embed' referencia el proveedor 'nan', que no esta declarado"),
    ).toEqual({ model: 'embed', field: 'provider' })
    expect(blameRegistryError('models.embed.provider\n  Field required')).toEqual({
      model: 'embed',
      field: 'provider',
    })
    const document = readRegistry(seed)!
    expect(modelsUsingProvider(document, 'nan')).toEqual([
      'deepseek-v4-flash',
      'deepseek-v4-flash-revisor',
      'embed',
    ])
    const moved = readRegistry(JSON.parse(JSON.stringify(seed)) as unknown)!
    moved.models['deepseek-v4-flash-revisor'] = {
      ...(moved.models['deepseek-v4-flash-revisor'] ?? {}),
      api_model: 'otro',
    }
    expect(catalogIdentity(moved)).not.toBe(catalogIdentity(document))
  })
})
