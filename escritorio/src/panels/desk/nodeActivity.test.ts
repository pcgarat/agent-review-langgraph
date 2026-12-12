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
          nodes: [{ name: 'scope', started_at: '2026-12-12T10:00:04.000Z', output: '' }],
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
              started_at: '2026-12-12T10:01:00.000Z',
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
              started_at: '2026-12-12T10:00:04.000Z',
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
              started_at: '2026-12-12T10:02:00.000Z',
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
          nodes: [{ name: 'reviewer', entered_at: '2026-12-12T10:00:00.000Z', started_at: '2026-12-12T10:01:00.000Z' }],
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
              started_at: '2026-12-12T10:00:08.000Z',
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
})
