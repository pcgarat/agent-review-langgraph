import { act, fireEvent, render, screen } from '@testing-library/react'
import { App, ConfigProvider } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'

import { WorkspaceProvider } from '@/config/workspace'
import { StackLogPanel } from '@/panels/StackLogPanel'
import { SessionProvider } from '@/session/session'
import { applySnapshot, note, resetStackLog } from '@/stackLog/store'
import type { PanelParams } from '@/workspace/registry'

function renderPanel() {
  return render(
    <ConfigProvider>
      <App>
        <SessionProvider example onLeaveExample={() => undefined}>
          <WorkspaceProvider mode="example">
            <StackLogPanel {...({ params: { panel: 'stackLog' } } as unknown as IDockviewPanelProps<PanelParams>)} />
          </WorkspaceProvider>
        </SessionProvider>
      </App>
    </ConfigProvider>,
  )
}

/** jsdom no maqueta: se fija la altura del contenido para ver adónde va el scroll. */
function sized(element: HTMLElement) {
  Object.defineProperty(element, 'scrollHeight', { configurable: true, value: 900 })
  return element
}

describe('panel del log del arranque', () => {
  beforeEach(() => resetStackLog())

  it('sigue el final al abrir y deja de seguirlo al desmarcar la casilla', () => {
    renderPanel()
    const follow = screen.getByRole('checkbox', { name: 'Seguir el final' })
    expect(follow).toBeChecked()
    const body = sized(screen.getByRole('log'))
    act(() => note('Pido el arranque'))
    expect(body.scrollTop).toBe(900)
    fireEvent.click(follow)
    expect(follow).not.toBeChecked()
    body.scrollTop = 10
    act(() => note('otra línea'))
    expect(body.scrollTop).toBe(10)
  })

  it('sigue el final aunque el log esté lleno y el número de líneas no cambie', () => {
    renderPanel()
    const body = sized(screen.getByRole('log'))
    const lines = (from: number) =>
      Array.from({ length: 5000 }, (_, index) => ({
        seq: from + index,
        at: '2026-12-07T05:40:01.000Z',
        kind: 'salida' as const,
        text: `l${from + index}`,
      }))
    act(() => applySnapshot({ run: 1, running: true, next: 5000, lines: lines(1) }))
    expect(body.scrollTop).toBe(900)
    body.scrollTop = 10
    act(() => applySnapshot({ run: 1, running: true, next: 5001, lines: [lines(5001)[0]!] }))
    expect(body.scrollTop).toBe(900)
  })

  it('pinta cada línea con su tipo', () => {
    renderPanel()
    act(() =>
      applySnapshot({
        run: 1,
        running: false,
        next: 1,
        lines: [
          {
            seq: 1,
            at: '2026-12-07T05:40:01.000Z',
            kind: 'error',
            text: "No se pudo ejecutar: FileNotFoundError: [Errno 2] No such file or directory: 'docker'",
          },
        ],
      }),
    )
    const line = screen.getByText(/FileNotFoundError/).closest('.stack-log__line')
    expect(line).toHaveAttribute('data-kind', 'error')
    expect(screen.getByText('Terminado')).toBeInTheDocument()
  })
})
