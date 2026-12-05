import { render, screen } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'

import type { DeploymentItem } from '@/api/types'
import { DeploymentSection } from '@/panels/DeploymentSection'

const secret: DeploymentItem = {
  name: 'llm_api_key',
  label: 'Clave del modelo',
  help: 'La referencia el registro de modelos. El valor no se muestra.',
  section: 'entorno',
  group: 'Modelo',
  kind: 'secret',
  configured: true,
  value: 'sk-no-debe-verse',
}

function renderSection(items: readonly DeploymentItem[]) {
  return render(
    <ConfigProvider>
      <App>
        <DeploymentSection items={items} announced searching={false} />
      </App>
    </ConfigProvider>,
  )
}

describe('sección de parámetros', () => {
  it('un secreto dice si está puesto y no enseña el valor', () => {
    renderSection([secret])
    const row = screen.getByTestId('deploy-llm_api_key')
    expect(row).toHaveTextContent('Configurado')
    expect(row).not.toHaveTextContent('sk-no-debe-verse')
  })

  it('un valor vacío se lee como sin valor', () => {
    renderSection([
      {
        name: 'teams_channel_id',
        label: 'Canal',
        help: 'Vacío: vale el primer canal que escriba.',
        section: 'teams',
        group: 'Canal',
        kind: 'value',
        value: '',
      },
    ])
    expect(screen.getByTestId('deploy-teams_channel_id')).toHaveTextContent('Sin valor')
  })

  it('sin anuncio explica por qué no hay valores', () => {
    render(
      <ConfigProvider>
        <App>
          <DeploymentSection items={[]} announced={false} searching={false} />
        </App>
      </ConfigProvider>,
    )
    expect(screen.getByText('El worker no ha anunciado el entorno')).toBeInTheDocument()
    expect(screen.queryByText('Esta sección no tiene parámetros.')).not.toBeInTheDocument()
  })
})
