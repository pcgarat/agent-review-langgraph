import { nodeActivity, promptRole, timeOfStreamId, type ReasoningSlice } from '@/panels/desk/nodeActivity'
import type { ReviewSessionDetail } from '@/panels/desk/reviewSession'

const NOW = Date.parse('2026-12-12T12:00:00.000Z')

function detail(patch: Partial<ReviewSessionDetail> = {}): ReviewSessionDetail {
  return {
    engine: 'llm',
    trace: { state: 'completed', nodes: [], reviewers: [] },
    launch: null,
    ...patch,
  }
}

describe('log de un nodo', () => {
  it('un paso cerrado sin hora de entrada no se queda en curso', () => {
    const model = nodeActivity(
      'scope',
      detail({
        trace: {
          state: 'completed',
          nodes: [{ name: 'scope', closed_at: '2026-12-12T10:00:04.000Z', output: '' }],
        },
      }),
      [],
      NOW,
    )
    expect(model.status.startsWith('Hecho')).toBe(true)
    expect(model.sections.find((item) => item.tone === 'output')?.body).toBe('Este paso no dejó salida.')
  })

  it('una persona sin dato de ejecución no se presenta como hecha', () => {
    const model = nodeActivity(
      'security',
      detail({
        trace: {
          state: 'completed',
          nodes: [
            {
              name: 'reviewer',
              entered_at: '2026-12-12T10:00:00.000Z',
              closed_at: '2026-12-12T10:01:00.000Z',
            },
          ],
          reviewers: [{ name: 'security', executed: null }],
        },
      }),
      [],
      NOW,
    )
    expect(model.status).toBe('Aún no se ha invocado.')
    expect(model.sections).toEqual([])
  })

  it('un nodo que no corrió no abre secciones', () => {
    const model = nodeActivity('scope', detail(), [], NOW)
    expect(model.status).toBe('Aún no se ha invocado.')
    expect(model.sections).toEqual([])
  })

  it('cuenta la visita, los pasos y la salida, cerrados en secciones', () => {
    const model = nodeActivity(
      'scope',
      detail({
        trace: {
          state: 'completed',
          nodes: [
            {
              name: 'scope',
              entered_at: '2026-12-12T10:00:00.000Z',
              closed_at: '2026-12-12T10:00:04.000Z',
              summary: { files: 2, ignored: 1 },
              tokens: 0,
              output: '2 ficheros en el diff',
            },
          ],
        },
      }),
      [],
      NOW,
    )
    expect(model.status).toContain('Hecho')
    expect(model.status).toContain('4 s')
    const titles = model.sections.map((item) => item.tone)
    expect(titles).toEqual(['invoke', 'steps', 'output'])
    expect(model.sections[1]?.body).toContain('2 ficheros')
    expect(model.sections[1]?.body).toContain('1 ignorado')
    expect(model.sections[2]?.body).toBe('2 ficheros en el diff')
    expect(model.sections.every((item) => item.atLabel !== '')).toBe(true)
  })

  it('una persona enseña la guía de la foto y el razonamiento antes de la salida', () => {
    const reasoning: ReasoningSlice = {
      role: 'correctness',
      node: 'correctness',
      batch: 1,
      total: 2,
      files: ['src/a.py'],
      text: 'miro el null',
      at: '2026-12-12T10:01:00.000Z',
      footer: '1 hallazgos · 20 tokens de razonamiento',
      failed: false,
    }
    const model = nodeActivity(
      'correctness',
      detail({
        launch: {
          overrides: {
            node_prompts: {
              correctness: { guide: 'Caza nulls.' },
            },
          },
        },
        trace: {
          state: 'completed',
          nodes: [
            {
              name: 'reviewer',
              entered_at: '2026-12-12T10:00:00.000Z',
              closed_at: '2026-12-12T10:02:00.000Z',
            },
          ],
          reviewers: [
            {
              name: 'correctness',
              executed: true,
              tokens: 40,
              output: '- [P1] Null',
              summary: { returned: 1, contract: 0, l0: 0, kept: 1 },
              readings: { turns: 1, tool_calls: 2, bytes_served: 80, files_read: ['src/a.py'] },
            },
          ],
        },
      }),
      [reasoning],
      NOW,
    )
    expect(model.sections.map((item) => item.tone)).toEqual([
      'invoke',
      'guide',
      'steps',
      'reasoning',
      'output',
    ])
    expect(model.sections[1]?.body).toBe('Caza nulls.')
    expect(model.sections[2]?.body).toContain('src/a.py')
    expect(model.sections[2]?.body).toContain('40 tokens')
    expect(model.sections[3]?.detail).toBe('lote 1/2')
    expect(model.sections[3]?.body).toContain('miro el null')
    expect(model.sections[4]?.body).toBe('- [P1] Null')
  })

  it('sin foto no presenta la guía de hoy como si la hubiera recibido', () => {
    const model = nodeActivity(
      'security',
      detail({
        trace: {
          state: 'completed',
          nodes: [{ name: 'reviewer', entered_at: '2026-12-12T10:00:00.000Z', closed_at: '2026-12-12T10:01:00.000Z' }],
          reviewers: [{ name: 'security', executed: true, output: '' }],
        },
      }),
      [],
      NOW,
    )
    const texts = model.sections.find((item) => item.tone === 'instructions')
    expect(texts?.body).toContain('No hay foto del arranque')
  })

  it('una persona que no entró no finge el prompt', () => {
    const model = nodeActivity(
      'security',
      detail({
        launch: { overrides: { node_prompts: { security: { guide: 'secretos' } } } },
        trace: {
          state: 'completed',
          reviewers: [{ name: 'security', executed: false }],
        },
      }),
      [],
      NOW,
    )
    expect(model.status).toBe('No se ejecutó.')
    expect(model.sections).toEqual([])
  })

  it('el verificador separa sistema e instrucciones', () => {
    const model = nodeActivity(
      'verify',
      detail({
        launch: {
          overrides: {
            node_prompts: {
              verifier: { system: 'Eres el verificador.', instructions: 'Confirma la cita.' },
            },
          },
        },
        trace: {
          state: 'completed',
          nodes: [
            {
              name: 'verify',
              entered_at: '2026-12-12T10:00:00.000Z',
              closed_at: '2026-12-12T10:00:08.000Z',
              output: '- f1: confirmed',
            },
          ],
        },
      }),
      [],
      NOW,
    )
    expect(model.sections.map((item) => item.tone)).toEqual([
      'invoke',
      'system',
      'instructions',
      'steps',
      'reasoning',
      'output',
    ])
    expect(model.sections[1]?.body).toBe('Eres el verificador.')
    expect(model.sections[2]?.body).toBe('Confirma la cita.')
  })

  it('el id del stream de Redis es la hora del suceso', () => {
    expect(timeOfStreamId('1734000000000-0')).toBe(new Date(1734000000000).toISOString())
    expect(timeOfStreamId('1-0')).toBeNull()
  })

  it('solo el revisor, el verificador, el corrector y las personas tienen prompt', () => {
    expect(promptRole('scope', 'llm')).toBeNull()
    expect(promptRole('correctness', 'llm')).toBe('correctness')
    expect(promptRole('verify', 'llm')).toBe('verifier')
    expect(promptRole('fix_dispatch', 'llm')).toBe('fixer')
    expect(promptRole('reviewer', 'llm')).toBeNull()
    expect(promptRole('reviewer', 'claude')).toBe('cli')
  })

  describe('razonamiento que no llega (075 D1)', () => {
    const ran = detail({
      trace: {
        state: 'completed',
        nodes: [
          { name: 'reviewer', entered_at: '2026-12-12T10:00:00.000Z', closed_at: '2026-12-12T10:02:00.000Z' },
        ],
        reviewers: [{ name: 'security', executed: true, tokens: 40 }],
      },
    })
    const reasoningOf = (model: ReturnType<typeof nodeActivity>) =>
      model.sections.filter((item) => item.tone === 'reasoning').map((item) => item.body)

    it('un lote sin texto y con 0 tokens de razonamiento dice que el modelo no razona', () => {
      const slice: ReasoningSlice = {
        role: 'security',
        node: 'security',
        batch: 1,
        total: 9,
        files: ['src/a.py'],
        text: '',
        at: '2026-12-12T10:01:00.000Z',
        footer: '0 hallazgos · 0 tokens de razonamiento',
        failed: false,
        reasoningTokens: 0,
      }
      const [body] = reasoningOf(nodeActivity('security', ran, [slice], NOW, true, true))
      expect(body).toContain('Este modelo no emitió razonamiento en este lote.')
      expect(body).not.toContain('Todavía')
    })

    it('sin eventos, el texto depende del canal y del fin del stream', () => {
      expect(reasoningOf(nodeActivity('security', ran, [], NOW, true, false))).toEqual([
        'Todavía no hay razonamiento de este nodo.',
      ])
      expect(reasoningOf(nodeActivity('security', ran, [], NOW, true, true))).toEqual([
        'Este nodo no emitió razonamiento.',
      ])
      expect(reasoningOf(nodeActivity('security', ran, [], NOW, false, false))[0]).toContain(
        'No hay razonamiento guardado',
      )
    })
  })

  describe('la ventana del nodo (075 D4)', () => {
    it('una pausa reanudada dice que esperó', () => {
      const model = nodeActivity(
        'hitl',
        detail({
          trace: {
            state: 'completed',
            nodes: [
              {
                name: 'hitl',
                entered_at: '2026-12-12T10:00:00.000Z',
                closed_at: '2026-12-12T11:00:00.000Z',
                waited: true,
              },
            ],
          },
        }),
        [],
        NOW,
      )
      expect(model.status.startsWith('Esperó')).toBe(true)
      expect(model.sections[0]?.body).toContain('Esperó 1 h 0 min')
    })

    it('una pausa sin reanudar sigue en pausa, y un paso fallido no tiene cierre', () => {
      const paused = nodeActivity(
        'hitl',
        detail({
          trace: {
            state: 'paused',
            nodes: [{ name: 'hitl', entered_at: '2026-12-12T11:00:00.000Z', waited: true }],
          },
        }),
        [],
        NOW,
      )
      expect(paused.status.startsWith('En pausa')).toBe(true)
      expect(paused.sections[0]?.body).toBe('En pausa desde hace 1 h 0 min.')

      const failed = nodeActivity(
        'publish',
        detail({
          trace: { state: 'completed', nodes: [{ name: 'publish', entered_at: '2026-12-12T11:00:00.000Z' }] },
        }),
        [],
        NOW,
      )
      expect(failed.sections[0]?.body).toBe('Sin cierre: el paso no terminó.')
    })
  })

  describe('lo que la ficha gana (075 bloque C)', () => {
    it('una persona dice la puerta, el tope, su duración y sus notas', () => {
      const model = nodeActivity(
        'project_standards',
        detail({
          trace: {
            state: 'completed',
            nodes: [
              { name: 'reviewer', entered_at: '2026-12-12T10:00:00.000Z', closed_at: '2026-12-12T10:10:00.000Z' },
            ],
            reviewers: [
              {
                name: 'project_standards',
                executed: true,
                declined: true,
                tokens: 300,
                output: '- [P2] Algo',
                duration_s: 95,
                findings_capped: [23, 10],
                notes: ['Riesgo: la caché no caduca'],
              },
            ],
          },
        }),
        [],
        NOW,
      )
      const body = (tone: string) => model.sections.find((item) => item.tone === tone)?.body ?? ''
      expect(body('invoke').split('\n')[0]).toBe('Duración 1 min 35 s.')
      expect(body('steps')).toContain('Declinada por la puerta; la despachó select.')
      expect(body('steps')).toContain('23 → 10: 13 hallazgos fuera por el tope de 10')
      expect(body('output')).toBe('- [P2] Algo\n\nNotas:\n- Riesgo: la caché no caduca')
    })

    it('llegar justo al tope no se presenta como recorte', () => {
      const model = nodeActivity(
        'security',
        detail({
          trace: {
            state: 'completed',
            nodes: [{ name: 'reviewer', entered_at: '2026-12-12T10:00:00.000Z', closed_at: '2026-12-12T10:01:00.000Z' }],
            reviewers: [{ name: 'security', executed: true, tokens: 5, findings_capped: [10, 10] }],
          },
        }),
        [],
        NOW,
      )
      const steps = model.sections.find((item) => item.tone === 'steps')?.body ?? ''
      expect(steps).toContain('10, el tope: el modelo pudo callarse alguno')
    })

    it('una salida recortada dice cuántos caracteres perdió', () => {
      const model = nodeActivity(
        'policy',
        detail({
          trace: {
            state: 'completed',
            nodes: [
              {
                name: 'policy',
                entered_at: '2026-12-12T10:00:00.000Z',
                closed_at: '2026-12-12T10:00:01.000Z',
                output: '- f1: publish…',
                output_truncated: 1234,
              },
            ],
          },
        }),
        [],
        NOW,
      )
      const output = model.sections.find((item) => item.tone === 'output')?.body ?? ''
      expect(output).toBe('- f1: publish…\n\nRecortada: 1234 caracteres.')
    })
  })

  it('seams es un nodo aunque también salga en reviewers', () => {
    const model = nodeActivity(
      'seams',
      detail({
        trace: {
          state: 'completed',
          nodes: [
            { name: 'reviewer', entered_at: '2026-12-12T10:00:00.000Z', closed_at: '2026-12-12T10:05:00.000Z' },
            {
              name: 'seams',
              entered_at: '2026-12-12T10:00:00.000Z',
              closed_at: '2026-12-12T10:05:00.000Z',
              output: 'Sin hallazgos en las costuras entre grupos.',
              tokens: 7,
            },
          ],
          reviewers: [{ name: 'seams', executed: true, tokens: 7 }],
        },
      }),
      [],
      NOW,
    )
    const output = model.sections.find((item) => item.tone === 'output')?.body ?? ''
    expect(output).toBe('Sin hallazgos en las costuras entre grupos.')
  })
})
