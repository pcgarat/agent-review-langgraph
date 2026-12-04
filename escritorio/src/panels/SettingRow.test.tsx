import { render, screen } from '@testing-library/react'
import { ConfigProvider } from 'antd'

import { rowsFrom } from '@/config/catalog'
import { exampleDocument } from '@/config/fixture'
import { SettingRow } from '@/panels/SettingRow'

const timeout = rowsFrom(exampleDocument.initial).find((row) => row.name === 'claude_timeout_s')!

function renderRow() {
  return render(
    <ConfigProvider>
      <SettingRow
        row={timeout}
        value="3600"
        initial={3600}
        locked={false}
        changed={false}
        awayFromStart={false}
        disabled={false}
        error={null}
        otherEngine={false}
        onChange={() => undefined}
        onRestore={() => undefined}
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
})
