import { fireEvent, render, screen } from '@testing-library/react'
import { ConfigProvider } from 'antd'

import { NodeHelp } from '@/config/NodeHelp'

describe('ayuda de un nodo', () => {
  it('abre el recorrido técnico de Claude y vuelve', () => {
    const onBack = vi.fn()
    render(
      <ConfigProvider>
        <NodeHelp role="cli" onBack={onBack} />
      </ConfigProvider>,
    )
    expect(screen.getByRole('heading', { name: 'Claude' })).toBeInTheDocument()
    expect(screen.getAllByText(/mode:agent/).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/merge-base/).length).toBeGreaterThan(0)
    fireEvent.click(screen.getByRole('button', { name: 'Volver a Nodos' }))
    expect(onBack).toHaveBeenCalledOnce()
  })

  it('explica que el nombre del rol no entra en el prompt de una persona', () => {
    render(
      <ConfigProvider>
        <NodeHelp role="security" onBack={() => undefined} />
      </ConfigProvider>,
    )
    expect(screen.getByRole('heading', { name: 'Seguridad' })).toBeInTheDocument()
    expect(screen.getByText(/Ese nombre no entra en el prompt/)).toBeInTheDocument()
    expect(screen.getByText(/pack_l1_context/)).toBeInTheDocument()
  })
})
