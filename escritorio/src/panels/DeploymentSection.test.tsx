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

function deploy(name: string, section: string, group: string, label: string): DeploymentItem {
  return { name, label, help: label, section, group, kind: 'value', value: 'x' }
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

  it('los grupos partidos del runner desaparecen al salir de la sección', () => {
    const runner = [
      deploy('claude_runner_port', 'runner', 'Proceso', 'Puerto'),
      deploy('claude_gateway_token', 'runner', 'Pasarela', 'Token'),
      deploy('claude_runner_token', 'runner', 'Acceso', 'Token del runner'),
      deploy('claude_bin', 'runner', 'Proceso', 'Comando'),
      deploy('claude_gateway_url', 'runner', 'Pasarela', 'Dirección'),
    ]
    const { rerender } = renderSection(runner)
    expect(screen.getAllByText('Proceso')).toHaveLength(1)
    expect(screen.getAllByText('Pasarela')).toHaveLength(1)
    expect(screen.getByTestId('deploy-claude_bin')).toBeInTheDocument()
    expect(screen.getByTestId('deploy-claude_gateway_url')).toBeInTheDocument()

    rerender(
      <ConfigProvider>
        <App>
          <DeploymentSection
            items={[deploy('log_level', 'entorno', 'Arranque', 'Nivel de log')]}
            announced
            searching={false}
          />
        </App>
      </ConfigProvider>,
    )
    expect(screen.queryByText('Pasarela')).not.toBeInTheDocument()
    expect(screen.queryByText('Proceso')).not.toBeInTheDocument()
    expect(screen.queryByTestId('deploy-claude_bin')).not.toBeInTheDocument()
    expect(screen.queryByTestId('deploy-claude_gateway_url')).not.toBeInTheDocument()
    expect(screen.getByText('Arranque')).toBeInTheDocument()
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
