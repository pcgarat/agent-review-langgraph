import { useState } from 'react'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it } from 'vitest'

import { DialControl } from './DialControl'
import type { DraftValue } from './draft'

/** El dial de turnos con su valor en estado, como lo tiene la página. */
function Turns({ initial, start }: { initial: number; start: string }) {
  const [value, setValue] = useState<DraftValue>(start)
  return (
    <>
      <DialControl
        name="claude_max_turns"
        initial={initial}
        value={value}
        disabled={false}
        onChange={setValue}
      />
      <output data-testid="valor">{String(value)}</output>
    </>
  )
}

const valor = () => screen.getByTestId('valor').textContent

describe('DialControl: tope de turnos', () => {
  it('apagado de inicio, encenderlo propone 200', async () => {
    render(<Turns initial={0} start="0" />)
    expect(screen.queryByRole('spinbutton')).toBeNull()
    await userEvent.click(screen.getByLabelText('Limitar turnos'))
    expect(valor()).toBe('200')
    expect(screen.getByRole('spinbutton')).toHaveValue(200)
  })

  it('apagar y volver a encender recupera el último valor', async () => {
    render(<Turns initial={50} start="50" />)
    const toggle = screen.getByLabelText('Limitar turnos')
    await userEvent.click(toggle)
    expect(valor()).toBe('0')
    expect(screen.queryByRole('spinbutton')).toBeNull()
    await userEvent.click(toggle)
    expect(valor()).toBe('50')
  })

  it('escribir un 0 no desmonta el campo mientras tiene el foco', async () => {
    render(<Turns initial={50} start="50" />)
    const input = screen.getByRole('spinbutton')
    await userEvent.clear(input)
    await userEvent.type(input, '0')
    expect(valor()).toBe('0')
    expect(screen.getByRole('spinbutton')).toHaveFocus()
    await userEvent.type(screen.getByRole('spinbutton'), '7')
    // jsdom normaliza «07» a «7» en un input numérico: lo que importa es que llega.
    expect(valor()).toBe('7')
  })

  it('al salir del campo, un 0 apaga el tope', async () => {
    render(<Turns initial={50} start="50" />)
    const input = screen.getByRole('spinbutton')
    await userEvent.clear(input)
    await userEvent.type(input, '0')
    await userEvent.tab()
    expect(screen.queryByRole('spinbutton')).toBeNull()
    expect(screen.getByLabelText('Limitar turnos')).not.toBeChecked()
  })
})

/** El dial documento con su valor en estado, como lo tiene la página. */
function Policy({ error = null }: { error?: string | null }) {
  const [value, setValue] = useState<DraftValue>('default_action: report\nrules: []\n')
  return (
    <DialControl
      name="autonomy_policy"
      initial={{ default_action: 'report', rules: [] }}
      value={value}
      disabled={false}
      error={error}
      onChange={setValue}
    />
  )
}

describe('DialControl: dial documento (040 IM16)', () => {
  it('se edita como YAML, no es de solo lectura', async () => {
    render(<Policy />)

    const field = screen.getByLabelText('autonomy_policy')
    expect(field).not.toHaveAttribute('readonly')

    await userEvent.clear(field)
    await userEvent.type(field, 'default_action: fix_auto')
    expect(field).toHaveValue('default_action: fix_auto')
  })

  it('pinta el mensaje del 400 en su dial', () => {
    render(<Policy error="YAML inválido (línea 2): bad" />)

    expect(screen.getByTestId('dial-autonomy_policy-error')).toHaveTextContent(
      'YAML inválido (línea 2)',
    )
    expect(screen.getByLabelText('autonomy_policy')).toHaveAttribute('aria-invalid', 'true')
  })

  it('un objeto se enseña como YAML legible', () => {
    render(
      <DialControl
        name="repo_profile"
        initial={{ image: 'ci' }}
        value={JSON.stringify({ image: 'ci' }, null, 2)}
        disabled={false}
        onChange={() => undefined}
      />,
    )

    expect(screen.getByLabelText('repo_profile')).toHaveValue('{\n  "image": "ci"\n}')
  })
})
