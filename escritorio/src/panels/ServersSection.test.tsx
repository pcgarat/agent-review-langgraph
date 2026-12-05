import { render, screen, within } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'

import { ServersSection } from '@/panels/ServersSection'
import { SessionProvider } from '@/session/session'
import { WorkspaceProvider } from '@/config/workspace'

function renderSection() {
  return render(
    <ConfigProvider>
      <App>
        <SessionProvider example onLeaveExample={() => undefined}>
          <WorkspaceProvider mode="example">
            <ServersSection />
          </WorkspaceProvider>
        </SessionProvider>
      </App>
    </ConfigProvider>,
  )
}

describe('sección Servidores', () => {
  it('pone el nombre, el estado y la explicación en ese orden', () => {
    renderSection()
    const row = screen.getByTestId('server-api')
    const name = within(row).getByText('API')
    const status = within(row).getByText('En marcha')
    const help = document.getElementById('server-api-help')
    expect(help?.textContent).toMatch(/salida del CI/)
    expect(status.compareDocumentPosition(name) & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy()
    expect(status.compareDocumentPosition(help!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('la clave del gateway, parada con salida correcta, se lee como hecha', () => {
    renderSection()
    const row = screen.getByTestId('server-nan-gateway-token')
    expect(row).toHaveTextContent('Hecho')
    expect(row).toHaveTextContent('clave interna del gateway')
  })
})
