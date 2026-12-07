import { fireEvent, render, screen } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'
import { useState } from 'react'

import type { VcsProvider } from '@/config/catalog'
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
  it('lo guardado manda; vacío cuenta como Bitbucket', () => {
    const field = { name: 'VCS_PROVIDER', title: '', help: '', generated: false, secret: false, set: true }
    expect(savedProvider(null)).toBeNull()
    expect(savedProvider({ fields: [{ ...field, value: 'github' }] })).toBe('github')
    expect(savedProvider({ fields: [{ ...field, value: '' }] })).toBe('twg')
  })

  it('elegir GitHub cambia el token y avisa a la ficha', () => {
    renderBlock()
    expect(screen.getByTestId('chosen')).toHaveTextContent('twg')
    expect(screen.getByLabelText('Token de Bitbucket')).toHaveAttribute('autocomplete', 'new-password')
    fireEvent.click(screen.getByText('GitHub'))
    expect(screen.getByTestId('chosen')).toHaveTextContent('github')
    expect(screen.getByLabelText('Token de GitHub')).toBeInTheDocument()
    expect(screen.queryByLabelText('Token de Bitbucket')).not.toBeInTheDocument()
    expect(screen.getByText('Sin guardar')).toBeInTheDocument()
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

  it('en el ejemplo no guarda', async () => {
    renderBlock()
    fireEvent.click(screen.getByText('GitHub'))
    fireEvent.click(screen.getByRole('button', { name: 'Guardar proveedor' }))
    expect(await screen.findByText('En el ejemplo no se guarda.')).toBeInTheDocument()
  })
})
