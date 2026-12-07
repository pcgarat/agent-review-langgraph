import { fireEvent, render, screen } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'

import { StackSection } from '@/panels/StackSection'
import { SessionProvider } from '@/session/session'
import { WorkspaceProvider } from '@/config/workspace'

function renderSection() {
  return render(
    <ConfigProvider>
      <App>
        <SessionProvider example onLeaveExample={() => undefined}>
          <WorkspaceProvider mode="example">
            <StackSection />
          </WorkspaceProvider>
        </SessionProvider>
      </App>
    </ConfigProvider>,
  )
}

describe('sección Arranque', () => {
  it('enseña si la clave está puesta y no el valor', () => {
    renderSection()
    const row = screen.getByTestId('stack-LLM_API_KEY')
    expect(row).toHaveTextContent('Vacío')
    expect(row).not.toHaveTextContent('sekreto')
    expect(screen.getByTestId('stack-CLAUDE_RUNNER_TOKEN')).toHaveTextContent('Generado')
  })

  it('el proveedor y sus tokens viven en Repositorio, no aquí (053 D5)', () => {
    renderSection()
    expect(screen.queryByTestId('stack-VCS_PROVIDER')).not.toBeInTheDocument()
    expect(screen.queryByTestId('stack-TWG_BBC_TOKEN')).not.toBeInTheDocument()
    expect(screen.queryByTestId('stack-GITHUB_TOKEN')).not.toBeInTheDocument()
  })

  it('el navegador no rellena las claves con la contraseña guardada', () => {
    renderSection()
    expect(screen.getByLabelText('Clave del modelo')).toHaveAttribute('autocomplete', 'new-password')
  })

  it('en el ejemplo no guarda ni arranca', async () => {
    renderSection()
    fireEvent.change(screen.getByLabelText('Clave del modelo'), {
      target: { value: 'token-nuevo' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }))
    expect(await screen.findByText('En el ejemplo no se guarda.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Arrancar el resto' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Arrancar' }))
    expect(await screen.findByText('En el ejemplo no se arranca.')).toBeInTheDocument()
  })
})
