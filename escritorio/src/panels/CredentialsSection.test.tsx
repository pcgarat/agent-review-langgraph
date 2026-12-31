import { fireEvent, render, screen } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'

import { exampleDocument } from '@/config/fixture'
import { CredentialsBody, showTwg, twgLabel } from '@/panels/CredentialsSection'

function renderBody(
  props: Partial<Parameters<typeof CredentialsBody>[0]> = {},
) {
  return render(
    <ConfigProvider>
      <App>
        <CredentialsBody
          example
          isOperador
          claude={{ active: true }}
          twg={{ override: false }}
          deployment={exampleDocument.deployment}
          onSaved={() => undefined}
          {...props}
        />
      </App>
    </ConfigProvider>,
  )
}

describe('credenciales', () => {
  it('nombra el estado del token de twg', () => {
    expect(twgLabel(true, true)).toBe('Sustituido desde el escritorio')
    expect(twgLabel(false, true)).toBe('El del arranque')
    expect(twgLabel(false, false)).toBe('Sin configurar')
    expect(showTwg('github')).toBe(false)
    expect(showTwg('twg')).toBe(true)
  })

  it('el ejemplo enseña la sesión y el token del arranque, y no guarda', async () => {
    renderBody()
    expect(screen.getByTestId('credential-claude-session')).toHaveTextContent('Guardada')
    expect(screen.getByTestId('credential-twg-bbc')).toHaveTextContent('El del arranque')
    const field = screen.getAllByPlaceholderText('Pegar el token nuevo')[0]
    const save = screen.getAllByRole('button', { name: 'Guardar' })[0]
    if (field === undefined || save === undefined) throw new Error('falta el formulario')
    fireEvent.change(field, { target: { value: 'token-nuevo' } })
    fireEvent.click(save)
    expect(await screen.findByText('En el ejemplo no se guarda.')).toBeInTheDocument()
  })

  it('enseña el final de la sesión y del token guardados', () => {
    renderBody({ claude: { active: true, tail: 'aB3d' }, twg: { override: true, tail: 'x7Qf' } })
    expect(screen.getByTestId('credential-claude-session')).toHaveTextContent('************aB3d')
    expect(screen.getByTestId('credential-twg-bbc')).toHaveTextContent('************x7Qf')
  })

  it('el navegador no rellena los tokens con la contraseña guardada', () => {
    renderBody()
    for (const field of screen.getAllByPlaceholderText('Pegar el token nuevo')) {
      expect(field).toHaveAttribute('autocomplete', 'new-password')
    }
  })

  it('un lector no ve los campos', () => {
    renderBody({ isOperador: false })
    expect(screen.queryByPlaceholderText('Pegar el token nuevo')).toBeNull()
    expect(screen.queryByRole('button', { name: 'Volver al del arranque' })).toBeNull()
  })

  it('con github no está la fila de twg', () => {
    renderBody({
      deployment: {
        announced: true,
        items: [{ name: 'vcs_provider', label: 'Proveedor', help: '', section: 'repositorio', group: 'Proveedor', kind: 'value', value: 'github' }],
      },
    })
    expect(screen.queryByTestId('credential-twg-bbc')).toBeNull()
    expect(screen.getByTestId('credential-claude-session')).toBeInTheDocument()
  })
})
