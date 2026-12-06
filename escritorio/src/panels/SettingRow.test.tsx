import { fireEvent, render, screen } from '@testing-library/react'

class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver

import { ConfigProvider } from 'antd'

import { rowsFrom } from '@/config/catalog'
import { exampleDocument } from '@/config/fixture'
import { SettingRow } from '@/panels/SettingRow'

const timeout = rowsFrom(exampleDocument.initial).find((row) => row.name === 'claude_timeout_s')!

function renderRow(overrides: { awayFromPublished?: boolean; awayFromFactory?: boolean; onFactory?: () => void } = {}) {
  return render(
    <ConfigProvider>
      <SettingRow
        row={timeout}
        value="3600"
        initial={3600}
        changed={false}
        awayFromPublished={overrides.awayFromPublished ?? false}
        awayFromFactory={overrides.awayFromFactory ?? false}
        disabled={false}
        error={null}
        otherEngine={false}
        onChange={() => undefined}
        onRestore={() => undefined}
        onFactory={overrides.onFactory ?? (() => undefined)}
        onBlur={() => undefined}
      />
    </ConfigProvider>,
  )
}

describe('fila de parámetro', () => {
  it('pone el nombre, el control y la explicación en ese orden', () => {
    renderRow()
    const label = screen.getByText('Tiempo máximo')
    const control = screen.getByLabelText('Tiempo máximo')
    const help = document.getElementById('param-claude_timeout_s-help')
    expect(help).not.toBeNull()
    expect(control.compareDocumentPosition(label) & Node.DOCUMENT_POSITION_PRECEDING).toBeTruthy()
    expect(control.compareDocumentPosition(help!) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(help).toHaveTextContent(/Si se agota, el trabajo queda en espera/)
    expect(control).toHaveAttribute('aria-describedby', 'param-claude_timeout_s-help')
  })

  it('dice el valor publicado y sin cambios no ofrece restaurar ni fábrica', () => {
    renderRow()
    expect(screen.getByText('Publicado: 3600')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Restaurar' })).toBeNull()
    expect(screen.queryByRole('button', { name: 'Valor de fábrica' })).toBeNull()
  })

  it('ofrece el valor de fábrica cuando el campo se aparta de él', () => {
    let pedido = false
    renderRow({ awayFromFactory: true, onFactory: () => (pedido = true) })
    fireEvent.click(screen.getByRole('button', { name: 'Valor de fábrica' }))
    expect(pedido).toBe(true)
  })

  it('pinta un grupo de interruptores y conserva el orden al encender uno', () => {
    const row = rowsFrom(exampleDocument.initial).find((item) => item.name === 'verifier_require_verified_for')!
    const changes: string[] = []
    render(
      <ConfigProvider>
        <SettingRow
          row={row}
          value="P0,P1"
          initial="P0,P1"
          changed={false}
          awayFromPublished={false}
          awayFromFactory={false}
          disabled={false}
          error={null}
          otherEngine={false}
          onChange={(value) => changes.push(String(value))}
          onRestore={() => undefined}
          onFactory={() => undefined}
          onBlur={() => undefined}
        />
      </ConfigProvider>,
    )
    const group = screen.getByRole('group', { name: 'Severidades que exigen verificación' })
    expect(group).toHaveClass('setting-tokens')
    expect(screen.queryByRole('checkbox')).toBeNull()
    expect(screen.getByRole('switch', { name: 'P0 · bloqueante' })).toBeChecked()
    expect(screen.getByRole('switch', { name: 'P2 · media' })).not.toBeChecked()
    fireEvent.click(screen.getByRole('switch', { name: 'P2 · media' }))
    expect(changes).toEqual(['P0,P1,P2'])
    fireEvent.click(screen.getByRole('switch', { name: 'P0 · bloqueante' }))
    expect(changes).toEqual(['P0,P1,P2', 'P1'])
  })

  it('un documento publicado no se pinta como objeto', () => {
    const row = rowsFrom(exampleDocument.initial).find((item) => item.name === 'models_registry')!
    const initial = exampleDocument.initial.models_registry
    render(
      <ConfigProvider>
        <SettingRow
          row={row}
          value={JSON.stringify(initial, null, 2)}
          initial={initial}
          changed={false}
          awayFromPublished={false}
          awayFromFactory={false}
          disabled={false}
          error={null}
          otherEngine={false}
          onChange={() => undefined}
          onRestore={() => undefined}
          onFactory={() => undefined}
          onBlur={() => undefined}
        />
      </ConfigProvider>,
    )
    expect(screen.getByText(/Publicado:/)).not.toHaveTextContent('[object Object]')
    expect(screen.getByText(/Publicado:/)).toHaveTextContent('providers')
  })
})
