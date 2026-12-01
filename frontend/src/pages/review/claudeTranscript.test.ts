import { readFileSync } from 'node:fs'
import path from 'node:path'

import {
  EMPTY_TRANSCRIPT,
  applyEvent,
  applyLines,
  childBlocks,
  diffLineKind,
  finalAnswer,
  footer,
  isDiff,
  readLines,
  rootBlocks,
  rootCount,
  toolHeadline,
  type Block,
  type ToolBlock,
  type Transcript,
} from './claudeTranscript'

/**
 * Los recortes son líneas tal como las escribe el CLI. El SSE las manda como un
 * JSON *string* (`_sse("line", line)`), así que se envuelven igual aquí.
 */
function fixture(name: string): string[] {
  const text = readFileSync(path.join(import.meta.dirname, 'fixtures', name), 'utf8')
  return text
    .split('\n')
    .filter((line) => line !== '')
    .map((line) => JSON.stringify(line))
}

function load(name: string): Transcript {
  return applyLines(EMPTY_TRANSCRIPT, fixture(name))
}

function sse(event: Record<string, unknown>): string {
  return JSON.stringify(JSON.stringify(event))
}

function tool(block: Block | undefined): ToolBlock {
  if (block?.kind !== 'tool') throw new Error(`no es una herramienta: ${block?.kind}`)
  return block
}

function headline(state: Transcript, block: Block | undefined, ended = false): string {
  const { verb, arg, notes } = toolHeadline(tool(block), state.cwd, ended)
  return [`${verb} ${arg}`.trim(), ...notes].join(' · ')
}

describe('recorte con subagente en primer plano', () => {
  const state = load('claude-primer-plano.jsonl')
  const root = rootBlocks(state, true)

  it('reduce la corrida a bloques y tira el servicio', () => {
    expect(root.map((block) => (block.kind === 'tool' ? block.name : block.kind))).toEqual([
      'notice',
      'thinking',
      'prose',
      'Read',
      'Bash',
      'Bash',
      'Write',
      'Agent',
    ])
    expect(root[0]).toMatchObject({ lines: [expect.stringContaining('unrecognized_model')] })
  })

  it('el Read completa su titular y el canal sale del prefijo', () => {
    const read = tool(root[3])
    expect(read.status).toBe('done')
    expect(headline(state, read)).toMatch(
      /^Read \/var\/claude-config\/skills\/ce-code-review\/references\/modes-and-output\.md · \d+ líneas$/,
    )
    const lines = readLines(read.body ?? '')
    expect(lines[0]).toEqual({ number: '1', text: '# Arguments, modes, and the deliverable' })
    expect(lines.some((line) => /^\d+\t/.test(line.text))).toBe(false)
  })

  it('un Bash con exit 1 y un Write rechazado fallan sin abrirse', () => {
    expect(headline(state, root[4])).toMatch(/^Bash echo "---LOG ALL---" .{0,80} · Exit code 1$/)
    // Sin las etiquetas de `<tool_use_error>` y recortado.
    expect(headline(state, root[6])).toBe(
      'Write · Error: No such tool available: Write. Write is disabled for this session, in subagents as well as h…',
    )
  })

  it('el Bash con diff se ve como diff', () => {
    const body = tool(root[5]).body ?? ''
    expect(isDiff(body)).toBe(true)
    expect(diffLineKind('@@ -574,6 +574,15 @@ class ReviewRequest(BaseModel):')).toBe('hunk')
    expect(diffLineKind('+    # El panel pide borrar')).toBe('add')
    expect(diffLineKind('--- a/src/x.py')).toBe('meta')
    expect(diffLineKind('-    viejo')).toBe('del')
  })

  it('el Agent agrupa sus herramientas y termina con su informe', () => {
    const agent = tool(root[7])
    expect(headline(state, agent)).toBe('Agent maintainability review')
    expect(agent.status).toBe('done')
    expect(agent.body).toContain('[Subagent hand-back]')
    const children = childBlocks(state, agent.key)
    // El prompt del subagente (`user` con texto) no es un bloque.
    expect(children.map((block) => block.kind)).toEqual(['tool'])
    expect(headline(state, children[0])).toMatch(/^Read .*maintainability-reviewer\.md · \d+ líneas$/)
  })

  it('sin result, el pie dice que el CLI no cerró la sesión', () => {
    expect(footer(state, false)).toBeNull()
    expect(footer(state, true)).toEqual({
      text: 'El CLI no cerró la sesión · 37 min 1 s',
      tone: 'neutral',
    })
  })
})

describe('recorte con subagente en segundo plano', () => {
  const lines = fixture('claude-segundo-plano.jsonl')

  it('el Agent sigue en curso tras «launched» y termina con task_notification', () => {
    const launched = applyLines(EMPTY_TRANSCRIPT, lines.slice(0, 3))
    const running = tool(rootBlocks(launched, false)[0])
    expect(running.status).toBe('running')
    expect(headline(launched, running)).toBe('Agent Correctness review · en segundo plano · en curso')

    const state = applyLines(launched, lines.slice(3))
    const done = tool(rootBlocks(state, false)[0])
    expect(done.status).toBe('done')
    expect(done.body).toContain('"reviewer": "correctness"')
  })

  it('suma los turnos de los tres result y no repite la última prosa', () => {
    const state = applyLines(EMPTY_TRANSCRIPT, lines)
    expect(footer(state, true)).toEqual({ text: 'Terminó · 25 turnos · 8 min 55 s', tone: 'ok' })
    expect(finalAnswer(state)).toBeNull()
    // Los textos de los `result` intermedios no se enseñan.
    const prose = rootBlocks(state, true).filter((block) => block.kind === 'prose')
    expect(prose).toHaveLength(1)
  })
})

describe('recorte con límite de sesión', () => {
  it('el pie dice «Se detuvo» con el motivo, sin duplicar el texto', () => {
    const state = load('claude-limite-de-sesion.jsonl')
    expect(footer(state, true)).toEqual({
      text: "Se detuvo · You've hit your session limit · resets 9:10am (UTC) · 1 turno · 0 ms",
      tone: 'stopped',
    })
    expect(finalAnswer(state)).toBeNull()
    expect(rootBlocks(state, true).map((block) => block.kind)).toEqual(['prose'])
  })
})

describe('reducer', () => {
  it('10.000 eventos de servicio devuelven el mismo estado (R8)', () => {
    const noise = Array.from({ length: 10_000 }, (_, i) =>
      sse({ type: 'system', subtype: 'thinking_tokens', uuid: `t${i}`, estimated_tokens: i }),
    )
    expect(applyLines(EMPTY_TRANSCRIPT, noise)).toBe(EMPTY_TRANSCRIPT)
  })

  it('aplicar dos veces la misma línea no cambia el estado (TC13)', () => {
    const lines = fixture('claude-primer-plano.jsonl').filter((line) => !line.includes('unrecognized'))
    const state = applyLines(EMPTY_TRANSCRIPT, lines)
    for (const line of lines) expect(applyEvent(state, line)).toBe(state)
  })

  it('no muta el estado anterior', () => {
    const before = applyEvent(
      EMPTY_TRANSCRIPT,
      sse({ type: 'assistant', uuid: 'a', message: { content: [{ type: 'tool_use', id: 't', name: 'Glob', input: { pattern: '*.py' } }] } }),
    )
    const after = applyEvent(
      before,
      sse({ type: 'user', uuid: 'b', message: { content: [{ type: 'tool_result', tool_use_id: 't', content: 'Found 2 files\na.py\nb.py' }] } }),
    )
    expect(tool(before.blocks.get('t')).status).toBe('running')
    expect(headline(after, after.blocks.get('t'))).toBe('Glob *.py · 2 ficheros')
  })

  it('un hijo que llega antes que su padre espera y, sin padre, sube a la raíz', () => {
    const child = sse({
      type: 'assistant',
      uuid: 'c',
      parent_tool_use_id: 'agente',
      message: { content: [{ type: 'text', text: 'hijo' }] },
    })
    const orphan = applyEvent(EMPTY_TRANSCRIPT, child)
    expect(rootBlocks(orphan, false)).toEqual([])
    expect(rootBlocks(orphan, true).map((block) => block.kind)).toEqual(['prose'])

    const adopted = applyEvent(
      orphan,
      sse({ type: 'assistant', uuid: 'p', message: { content: [{ type: 'tool_use', id: 'agente', name: 'Agent', input: { description: 'x' } }] } }),
    )
    expect(rootBlocks(adopted, true).map((block) => block.kind)).toEqual(['tool'])
    expect(childBlocks(adopted, 'agente')).toHaveLength(1)
  })

  it('el autoscroll no se mueve al completar una herramienta ni al añadir un hijo (TC10)', () => {
    const start = applyEvent(
      EMPTY_TRANSCRIPT,
      sse({ type: 'assistant', uuid: 'a', message: { content: [{ type: 'tool_use', id: 'g', name: 'Agent', input: {} }] } }),
    )
    const withChild = applyEvent(
      start,
      sse({ type: 'assistant', uuid: 'b', parent_tool_use_id: 'g', message: { content: [{ type: 'text', text: 'dentro' }] } }),
    )
    const done = applyEvent(
      withChild,
      sse({ type: 'user', uuid: 'c', message: { content: [{ type: 'tool_result', tool_use_id: 'g', content: 'informe' }] } }),
    )
    expect(rootCount(start, false)).toBe(1)
    expect(rootCount(withChild, false)).toBe(1)
    expect(rootCount(done, false)).toBe(1)
  })

  it('un texto que entero es JSON es un bloque de código formateado (TC14)', () => {
    const state = applyEvent(
      EMPTY_TRANSCRIPT,
      sse({ type: 'assistant', uuid: 'j', message: { content: [{ type: 'text', text: ' {"status":"complete","findings":[]} ' }] } }),
    )
    expect(rootBlocks(state, false)[0]).toMatchObject({
      kind: 'json',
      pretty: '{\n  "status": "complete",\n  "findings": []\n}',
    })
  })

  it('la respuesta que solo está en result se enseña', () => {
    const state = applyEvent(
      EMPTY_TRANSCRIPT,
      sse({ type: 'result', subtype: 'success', is_error: false, num_turns: 3, result: 'Hecho.', uuid: 'r' }),
    )
    expect(finalAnswer(state)).toBe('Hecho.')
    expect(footer(state, false)?.text).toBe('Terminó · 3 turnos · —')
  })

  it('traduce los motivos conocidos y deja el resto tal cual', () => {
    const stop = (subtype: string) =>
      footer(applyEvent(EMPTY_TRANSCRIPT, sse({ type: 'result', subtype, num_turns: 1, uuid: subtype })), true)?.text
    expect(stop('error_max_turns')).toBe('Se detuvo · tope de turnos · 1 turno · —')
    expect(stop('error_raro')).toBe('Se detuvo · error_raro · 1 turno · —')
  })

  it('al acabar el stream, una herramienta sin resultado dice «sin resultado»', () => {
    const state = applyEvent(
      EMPTY_TRANSCRIPT,
      sse({ type: 'assistant', uuid: 'a', message: { content: [{ type: 'tool_use', id: 'b', name: 'Bash', input: { command: 'sleep 999' } }] } }),
    )
    const { tone, notes } = toolHeadline(tool(state.blocks.get('b')), null, true)
    expect(tone).toBe('missing')
    expect(notes).toEqual(['sin resultado'])
  })

  it('un resultado sin herramienta es un aviso y el contenido no textual se omite', () => {
    const state = applyEvent(
      EMPTY_TRANSCRIPT,
      sse({ type: 'user', uuid: 'u', message: { content: [{ type: 'tool_result', tool_use_id: 'nadie', content: [{ type: 'image' }] }] } }),
    )
    expect(rootBlocks(state, false)[0]).toMatchObject({ kind: 'notice', lines: ['contenido no textual omitido'] })
  })
})

describe('titulares', () => {
  const cwd = '/repo'
  const make = (name: string, input: Record<string, unknown>, body: string | null = null): ToolBlock => ({
    kind: 'tool',
    key: 'k',
    name,
    input,
    status: body === null ? 'running' : 'done',
    body,
    failure: null,
    background: false,
  })
  const text = (block: ToolBlock) => {
    const { verb, arg, notes } = toolHeadline(block, cwd, false)
    return [`${verb} ${arg}`.trim(), ...notes].join(' · ')
  }

  it('Read recorta la ruta al cwd y dice el rango', () => {
    expect(text(make('Read', { file_path: '/repo/src/a.py', offset: 10, limit: 5 }))).toBe(
      'Read src/a.py · líneas 10–14 · en curso',
    )
    expect(text(make('Read', { file_path: '/otro/a.py' }))).toBe('Read /otro/a.py · en curso')
  })

  it('Grep cuenta según output_mode', () => {
    expect(text(make('Grep', { pattern: 'foo', path: '/repo/src' }, 'src/a.py\nsrc/b.py\n'))).toBe(
      'Grep "foo" src · 2 ficheros',
    )
    expect(text(make('Grep', { pattern: 'foo', output_mode: 'content' }, 'a.py:1:foo\na.py:7:foo'))).toBe(
      'Grep "foo" · 2 coincidencias',
    )
    expect(text(make('Grep', { pattern: 'foo', output_mode: 'count' }, 'a.py:3\nb.py:4'))).toBe(
      'Grep "foo" · 7 coincidencias',
    )
  })

  it('Bash va en una línea de 80 caracteres', () => {
    const headline = toolHeadline(make('Bash', { command: `git log\n${'x'.repeat(100)}` }), cwd, false)
    expect(headline.arg).toHaveLength(80)
    expect(headline.arg.startsWith('git log x')).toBe(true)
  })

  it('una forma inesperada deja el verbo solo', () => {
    expect(text(make('Read', { file_path: 3 }))).toBe('Read · en curso')
    expect(text(make('Skill', { skill: 'x' }, 'hecho'))).toBe('Skill')
  })

  it('el canal numera desde 1 si el prefijo no encaja', () => {
    expect(readLines('a\nb\n')).toEqual([
      { number: '1', text: 'a' },
      { number: '2', text: 'b' },
    ])
    expect(readLines('  7→x\n  8→y')).toEqual([
      { number: '7', text: 'x' },
      { number: '8', text: 'y' },
    ])
  })
})
