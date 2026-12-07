import { fireEvent, render, screen, within } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'

import { rowsFrom } from '@/config/catalog'
import { exampleDocument } from '@/config/fixture'
import { WorkspaceProvider } from '@/config/workspace'
import { RegistrySection } from '@/panels/RegistrySection'
import { SessionProvider } from '@/session/session'

const row = rowsFrom(exampleDocument.initial).find((item) => item.name === 'models_registry')!

function renderRegistry() {
  return render(
    <ConfigProvider>
      <App>
        <SessionProvider example onLeaveExample={() => undefined}>
          <WorkspaceProvider mode="example">
            <RegistrySection row={{ ...row, otherEngine: false }} />
          </WorkspaceProvider>
        </SessionProvider>
      </App>
    </ConfigProvider>,
  )
}

describe('registro de modelos', () => {
  it('pinta un control por campo y marca el chat sin ventana', () => {
    renderRegistry()
    const provider = screen.getByTestId('provider-nan')
    expect(within(provider).getByLabelText('URL base de nan')).toHaveValue('https://api.nan.builders/v1')
    expect(within(provider).getByLabelText('Clave de nan')).toHaveValue('${LLM_API_KEY}')
    expect(screen.queryByDisplayValue(/"providers"/)).toBeNull()

    const model = screen.getByTestId('model-deepseek-v4-flash')
    expect(within(model).getByLabelText('Ventana de deepseek-v4-flash')).toHaveValue('1048576')
    expect(within(model).getByRole('button', { name: /Ver en Nodos/ })).toHaveTextContent('Seguridad')
    expect(screen.getByText('1 modelo de chat sin ventana de contexto')).toBeInTheDocument()
    expect(screen.getByTestId('model-sin-ventana')).toHaveTextContent('Sin ventana de contexto')
    expect(screen.getAllByRole('button', { name: 'Cargar del catálogo' })[0]).toBeDisabled()
    expect(screen.getByText('El ejemplo no consulta el catálogo.')).toBeInTheDocument()
  })

  it('bajar el techo por debajo del pedido lo dice y no impide el formulario', () => {
    renderRegistry()
    const model = screen.getByTestId('model-deepseek-v4-flash')
    const ceiling = within(model).getByLabelText('Salida máxima de deepseek-v4-flash')
    fireEvent.change(ceiling, { target: { value: '100' } })
    fireEvent.blur(ceiling)
    expect(model).toHaveTextContent('Piden más que el techo')
    expect(model).toHaveTextContent('2048')
    expect(screen.getByRole('button', { name: 'Añadir proveedor' })).toBeEnabled()
  })

  it('renombrar un modelo usado pide las dos salidas', () => {
    renderRegistry()
    const model = screen.getByTestId('model-deepseek-v4-flash')
    const key = within(model).getByLabelText('Clave de deepseek-v4-flash')
    fireEvent.change(key, { target: { value: 'flash-nuevo' } })
    fireEvent.blur(key)
    expect(screen.getByRole('button', { name: 'Solo el nombre' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Cambiar también los roles' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }))
    expect(screen.queryByRole('button', { name: 'Solo el nombre' })).toBeNull()
  })
})
