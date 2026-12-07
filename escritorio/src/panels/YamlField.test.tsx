import { fireEvent, render, screen } from '@testing-library/react'

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver

import { ConfigProvider } from 'antd'

import { rowsFrom } from '@/config/catalog'
import { exampleDocument } from '@/config/fixture'
import { rejectedField } from '@/config/failures'
import type { DraftValue } from '@/config/draft'
import { ApiError } from '@/api/client'
import { SettingRow } from '@/panels/SettingRow'
import { yamlErrorLine } from '@/panels/YamlField'

const policy = rowsFrom(exampleDocument.initial).find((row) => row.name === 'repo_profile')!

function renderDocument(overrides: { error?: string | null; onChange?: (value: DraftValue) => void } = {}) {
  return render(
    <ConfigProvider>
      <SettingRow
        row={policy}
        value={'image: ci\nchecks:\n  - make test\n'}
        initial={exampleDocument.initial.repo_profile}
        changed={false}
        awayFromPublished={false}
        awayFromFactory={false}
        disabled={false}
        error={overrides.error ?? null}
        otherEngine={false}
        onChange={overrides.onChange ?? (() => undefined)}
        onRestore={() => undefined}
        onFactory={() => undefined}
        onBlur={() => undefined}
      />
    </ConfigProvider>,
  )
}

describe('editor YAML de un dial documento (040 IM16)', () => {
  it('escribe: el control deja de ser de solo lectura', () => {
    const onChange = vi.fn()
    renderDocument({ onChange })

    const field = screen.getByLabelText(policy.label)
    expect(field).not.toHaveAttribute('readonly')

    fireEvent.change(field, { target: { value: 'image: otra\n' } })
    expect(onChange).toHaveBeenCalledWith('image: otra\n')
  })

  it('señala la línea que nombra el 400 del servidor', () => {
    renderDocument({ error: 'YAML inválido (línea 3): expected <block end>' })

    expect(screen.getByTestId('param-repo_profile-line')).toHaveTextContent('Línea 3')
    expect(screen.getByLabelText(policy.label)).toHaveAttribute('aria-invalid', 'true')
  })

  it('sin error no pinta la franja ni marca el campo', () => {
    renderDocument({ error: null })

    expect(screen.queryByTestId('param-repo_profile-line')).not.toBeInTheDocument()
    expect(screen.getByLabelText(policy.label)).toHaveAttribute('aria-invalid', 'false')
  })
})

describe('línea del error de YAML', () => {
  it('lee la línea del mensaje del servidor', () => {
    expect(yamlErrorLine('YAML inválido (línea 7): mapping values')).toBe(7)
    expect(yamlErrorLine('YAML inválido: falta la clave')).toBeNull()
    expect(yamlErrorLine(null)).toBeNull()
  })
})

describe('dial culpado en un 400', () => {
  it('saca el dial y su mensaje del cuerpo anidado de FastAPI', () => {
    const error = new ApiError(400, {
      detail: { detail: 'YAML inválido (línea 2): bad', field: 'repo_profile' },
    })

    expect(rejectedField(error)).toEqual({
      name: 'repo_profile',
      message: 'YAML inválido (línea 2): bad',
    })
  })

  it('ignora un 400 sin dial y cualquier otro estado', () => {
    expect(rejectedField(new ApiError(400, { detail: { detail: 'otra cosa' } }))).toBeNull()
    expect(
      rejectedField(new ApiError(409, { detail: { detail: 'x', field: 'repo_profile' } })),
    ).toBeNull()
  })
})
