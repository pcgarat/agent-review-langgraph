import { fireEvent, render, screen } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'
import { useState } from 'react'

import type { SectionId } from '@/config/catalog'
import { useWorkspace, WorkspaceProvider } from '@/config/workspace'
import { PendingChanges } from '@/panels/PendingChanges'
import { SessionProvider } from '@/session/session'

function Harness() {
  const workspace = useWorkspace()
  const [revealed, setRevealed] = useState<SectionId | null>(null)
  return (
    <>
      <button type="button" onClick={() => workspace.update('llm_max_findings', '3')}>
        Cambiar hallazgos
      </button>
      <button type="button" onClick={() => workspace.update('llm_budget_tokens_per_pr', '9')}>
        Cambiar presupuesto
      </button>
      <div data-testid="revealed">{revealed ?? ''}</div>
      <PendingChanges onReveal={setRevealed} />
    </>
  )
}

function renderHarness() {
  return render(
    <ConfigProvider>
      <App>
        <SessionProvider example onLeaveExample={() => undefined}>
          <WorkspaceProvider mode="example">
            <Harness />
          </WorkspaceProvider>
        </SessionProvider>
      </App>
    </ConfigProvider>,
  )
}

describe('cambios sin publicar', () => {
  it('no ocupa sitio hasta que hay un cambio', () => {
    renderHarness()
    expect(screen.queryByRole('complementary', { name: 'Cambios sin publicar' })).not.toBeInTheDocument()
  })

  it('lista el valor publicado y el nuevo, y deshace solo esa fila', () => {
    renderHarness()
    fireEvent.click(screen.getByRole('button', { name: 'Cambiar hallazgos' }))
    fireEvent.click(screen.getByRole('button', { name: 'Cambiar presupuesto' }))
    const panel = screen.getByRole('complementary', { name: 'Cambios sin publicar' })
    expect(panel).toHaveTextContent('2 cambios')
    expect(panel).toHaveTextContent('Hallazgos por revisor')
    expect(panel).toHaveTextContent('Publicado')
    expect(panel).toHaveTextContent('12')
    expect(panel).toHaveTextContent('3')
    fireEvent.click(screen.getByRole('button', { name: 'Deshacer Hallazgos por revisor' }))
    expect(panel).toHaveTextContent('1 cambio')
    expect(panel).not.toHaveTextContent('Hallazgos por revisor')
    expect(panel).toHaveTextContent('Presupuesto de tokens')
  })

  it('descartar cierra el panel y el nombre lleva a la sección', () => {
    renderHarness()
    fireEvent.click(screen.getByRole('button', { name: 'Cambiar hallazgos' }))
    fireEvent.click(screen.getByRole('button', { name: 'Hallazgos por revisor' }))
    expect(screen.getByTestId('revealed')).toHaveTextContent('lotes')
    fireEvent.click(screen.getByRole('button', { name: 'Descartar' }))
    expect(screen.queryByRole('complementary', { name: 'Cambios sin publicar' })).not.toBeInTheDocument()
  })
})
