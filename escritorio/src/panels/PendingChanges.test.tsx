import { act, fireEvent, render, screen } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'
import { useState } from 'react'

import type { SectionId } from '@/config/catalog'
import { chooseProvider, resetStackDraft, setProviderToken, setStackEnv } from '@/config/stackDraft'
import { useWorkspace, WorkspaceProvider } from '@/config/workspace'
import { PendingChanges } from '@/panels/PendingChanges'
import { api } from '@/api/client'
import { refreshPending, resetPending } from '@/restart/pending'
import { SessionProvider } from '@/session/session'
import { EXAMPLE_STACK_ENV } from '@/panels/StackSection'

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
      <button type="button" onClick={() => workspace.update('github_repo', 'otro')}>
        Cambiar repositorio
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
  beforeEach(() => resetStackDraft())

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

  it('avisa antes de publicar de qué servidor habrá que reiniciar', () => {
    renderHarness()
    fireEvent.click(screen.getByRole('button', { name: 'Cambiar repositorio' }))
    const panel = screen.getByRole('complementary', { name: 'Cambios sin publicar' })
    expect(panel).toHaveTextContent('Al publicar habrá que reiniciar')
    expect(panel).toHaveTextContent('worker: Repositorio de GitHub')
  })

  it('sin cambios, sigue a la vista mientras hay un reinicio pendiente', async () => {
    vi.spyOn(api, 'get').mockResolvedValue({
      available: true,
      services: [
        {
          name: 'worker',
          action: 'recreate',
          restartable: true,
          reasons: [
            { kind: 'env', name: 'VCS_PROVIDER' },
            { kind: 'dial', name: 'github_repo' },
          ],
        },
        { name: 'web', action: 'restart', restartable: false, reasons: [{ kind: 'dial', name: 'progress_key' }] },
      ],
    })
    await refreshPending()
    try {
      renderHarness()
      const panel = screen.getByRole('complementary', { name: 'Cambios sin publicar' })
      expect(panel).toHaveTextContent('Reinicio pendiente')
      expect(panel).toHaveTextContent('worker: Proveedor, Repositorio de GitHub (se vuelve a crear)')
      expect(panel).toHaveTextContent('docker compose restart web')
      expect(screen.getByRole('button', { name: 'Reiniciar' })).toBeEnabled()
      expect(screen.queryByRole('button', { name: 'Publicar' })).not.toBeInTheDocument()
    } finally {
      vi.restoreAllMocks()
      resetPending()
    }
  })

  describe('el proveedor de data/stack.env', () => {
    it('sale como un cambio más, junto a los diales', () => {
      setStackEnv(EXAMPLE_STACK_ENV)
      renderHarness()
      act(() => chooseProvider('github'))
      fireEvent.click(screen.getByRole('button', { name: 'Cambiar hallazgos' }))
      const panel = screen.getByRole('complementary', { name: 'Cambios sin publicar' })
      expect(panel).toHaveTextContent('2 cambios')
      expect(panel).toHaveTextContent('Proveedor')
      expect(panel).toHaveTextContent('Repositorio · data/stack.env')
      expect(panel).toHaveTextContent('Bitbucket')
      expect(panel).toHaveTextContent('GitHub')
      expect(panel).toHaveTextContent('se vuelven a crear los servicios que lo leen')
      expect(screen.getByRole('button', { name: 'Publicar' })).toBeEnabled()
    })

    it('el token escrito es otra fila y no enseña el valor', () => {
      setStackEnv(EXAMPLE_STACK_ENV)
      renderHarness()
      act(() => setProviderToken('secreto-de-bitbucket'))
      const panel = screen.getByRole('complementary', { name: 'Cambios sin publicar' })
      expect(panel).toHaveTextContent('Token de Bitbucket')
      expect(panel).toHaveTextContent('Nuevo')
      expect(panel).not.toHaveTextContent('secreto-de-bitbucket')
    })

    it('deshacer el proveedor quita su fila y lleva a Repositorio', () => {
      setStackEnv(EXAMPLE_STACK_ENV)
      renderHarness()
      act(() => chooseProvider('github'))
      fireEvent.click(screen.getByRole('button', { name: 'Proveedor' }))
      expect(screen.getByTestId('revealed')).toHaveTextContent('repositorio')
      fireEvent.click(screen.getByRole('button', { name: 'Deshacer Proveedor' }))
      expect(screen.queryByRole('complementary', { name: 'Cambios sin publicar' })).not.toBeInTheDocument()
    })

    it('descartar también lo quita', () => {
      setStackEnv(EXAMPLE_STACK_ENV)
      renderHarness()
      act(() => chooseProvider('github'))
      fireEvent.click(screen.getByRole('button', { name: 'Descartar' }))
      expect(screen.queryByRole('complementary', { name: 'Cambios sin publicar' })).not.toBeInTheDocument()
    })

    it('publicar en el ejemplo no escribe data/stack.env y vacía el borrador', async () => {
      setStackEnv(EXAMPLE_STACK_ENV)
      renderHarness()
      act(() => chooseProvider('github'))
      fireEvent.click(screen.getByRole('button', { name: 'Publicar' }))
      expect(await screen.findByText('En el ejemplo no se guarda data/stack.env.')).toBeInTheDocument()
      expect(screen.queryByRole('complementary', { name: 'Cambios sin publicar' })).not.toBeInTheDocument()
    })
  })
})
