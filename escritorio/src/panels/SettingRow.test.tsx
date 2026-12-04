import { fireEvent, render, screen } from '@testing-library/react'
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
})
