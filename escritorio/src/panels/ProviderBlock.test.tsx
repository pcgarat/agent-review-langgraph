import { fireEvent, render, screen } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'
import { useState } from 'react'

import type { VcsProvider } from '@/config/catalog'
import { resetStackDraft } from '@/config/stackDraft'
import { WorkspaceProvider } from '@/config/workspace'
import { ProviderBlock, savedProvider } from '@/panels/ProviderBlock'
import { SessionProvider } from '@/session/session'

function Harness({ announced }: { announced: VcsProvider | null }) {
  const [chosen, setChosen] = useState<VcsProvider | null>(null)
  const [shown, setShown] = useState(true)
  return (
    <>
      <div data-testid="chosen">{chosen ?? ''}</div>
      <button type="button" onClick={() => setShown(false)}>
        Ocultar
      </button>
      {shown ? <ProviderBlock announced={announced} onProvider={setChosen} /> : null}
    </>
  )
}

function renderBlock(announced: VcsProvider | null = null) {
  return render(
    <ConfigProvider>
      <App>
        <SessionProvider example onLeaveExample={() => undefined}>
          <WorkspaceProvider mode="example">
            <Harness announced={announced} />
          </WorkspaceProvider>
        </SessionProvider>
      </App>
    </ConfigProvider>,
  )
}

describe('bloque Proveedor de Repositorio', () => {
  beforeEach(() => resetStackDraft())

  it('lo guardado manda; vacío cuenta como GitHub, el de fábrica', () => {
    const field = { name: 'VCS_PROVIDER', title: '', help: '', generated: false, secret: false, set: true }
    expect(savedProvider(null)).toBeNull()
    expect(savedProvider({ fields: [{ ...field, value: 'github' }] })).toBe('github')
    expect(savedProvider({ fields: [{ ...field, value: '' }] })).toBe('github')
  })

  it('elegir GitHub cambia el token y avisa a la ficha', () => {
    renderBlock()
    expect(screen.getByTestId('chosen')).toHaveTextContent('twg')
    expect(screen.getByLabelText('Token de Bitbucket')).toHaveAttribute('autocomplete', 'new-password')
    fireEvent.click(screen.getByText('GitHub'))
    expect(screen.getByTestId('chosen')).toHaveTextContent('github')
    expect(screen.getByLabelText('Token de GitHub')).toBeInTheDocument()
    expect(screen.queryByLabelText('Token de Bitbucket')).not.toBeInTheDocument()
    expect(screen.getByText('Sin publicar')).toBeInTheDocument()
  })

  it('cambiar de proveedor vacía el token escrito', () => {
    renderBlock()
    fireEvent.change(screen.getByLabelText('Token de Bitbucket'), { target: { value: 'de-bitbucket' } })
    fireEvent.click(screen.getByText('GitHub'))
    expect(screen.getByLabelText('Token de GitHub')).toHaveValue('')
  })

  it('al desmontarse la ficha vuelve al proveedor anunciado', () => {
    renderBlock()
    fireEvent.click(screen.getByText('GitHub'))
    expect(screen.getByTestId('chosen')).toHaveTextContent('github')
    fireEvent.click(screen.getByText('Ocultar'))
    expect(screen.getByTestId('chosen')).toHaveTextContent('')
  })

  it('dice qué está en marcha si no coincide con lo guardado', () => {
    renderBlock('github')
    expect(screen.getByText('En marcha: GitHub')).toBeInTheDocument()
  })

  it('no tiene botón propio: se aplica con Publicar', () => {
    renderBlock()
    fireEvent.click(screen.getByText('GitHub'))
    expect(screen.queryByRole('button', { name: 'Guardar proveedor' })).not.toBeInTheDocument()
  })

  it('la elección sigue pendiente al volver a la sección', () => {
    const { unmount } = renderBlock()
    fireEvent.click(screen.getByText('GitHub'))
    unmount()
    renderBlock()
    expect(screen.getByTestId('chosen')).toHaveTextContent('github')
    expect(screen.getByText('Sin publicar')).toBeInTheDocument()
  })

  it('volver a elegir el guardado deshace la elección', () => {
    renderBlock()
    fireEvent.click(screen.getByText('GitHub'))
    fireEvent.click(screen.getByText('Bitbucket'))
    expect(screen.queryByText('Sin publicar')).not.toBeInTheDocument()
  })
})
