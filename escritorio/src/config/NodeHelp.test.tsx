import { fireEvent, render, screen } from '@testing-library/react'

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver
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

  it('explica que el nombre del rol no entra en el prompt de un revisor', () => {
    render(
      <ConfigProvider>
        <NodeHelp role="security" onBack={() => undefined} />
      </ConfigProvider>,
    )
    expect(screen.getByRole('heading', { name: 'Seguridad' })).toBeInTheDocument()
    expect(screen.getByText(/Ese nombre no entra en el prompt/)).toBeInTheDocument()
    expect(screen.getByText(/pack_l1_context/)).toBeInTheDocument()
  })

  it('enseña la persona de la skill en solo lectura, también en arquitectura', () => {
    const { unmount } = render(
      <ConfigProvider>
        <NodeHelp role="security" onBack={() => undefined} />
      </ConfigProvider>,
    )
    expect(screen.getByText(/La ficha edita la guía/)).toBeInTheDocument()
    expect(screen.queryByText(/no el documento de la ficha/)).toBeNull()
    const skill = screen.getByLabelText('Persona de la skill')
    expect(skill).toHaveAttribute('readonly')
    expect((skill as HTMLTextAreaElement).value.length).toBeGreaterThan(100)
    unmount()

    render(
      <ConfigProvider>
        <NodeHelp role="arch" onBack={() => undefined} />
      </ConfigProvider>,
    )
    expect(screen.getByLabelText('Persona de la skill')).toBeInTheDocument()
  })

  it('cuenta la ventana del corrector', () => {
    render(
      <ConfigProvider>
        <NodeHelp role="fixer" onBack={() => undefined} />
      </ConfigProvider>,
    )
    expect(screen.getAllByText(/fixer_window_lines/).length).toBeGreaterThan(0)
  })
})
