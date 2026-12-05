import type { DockviewApi } from 'dockview-react'

import { openNodeHelp } from '@/workspace/nodeHelp'

describe('pestaña de ayuda de un nodo', () => {
  it('se abre junto a Configuración y no se duplica', () => {
    const added: unknown[] = []
    const active: string[] = []
    const panels = new Map<string, { api: { setActive: () => void } }>()
    const api = {
      getPanel(id: string) {
        return panels.get(id)
      },
      addPanel(options: { id: string }) {
        added.push(options)
        panels.set(options.id, {
          api: { setActive: () => active.push(options.id) },
        })
      },
    }

    openNodeHelp(api as unknown as DockviewApi, 'settings', 'security')
    openNodeHelp(api as unknown as DockviewApi, 'settings', 'security')

    expect(added).toEqual([
      {
        id: 'node-help-security',
        component: 'nodeHelp',
        title: 'Seguridad',
        params: { panel: 'nodeHelp', role: 'security' },
        position: { referencePanel: 'settings', direction: 'within' },
      },
    ])
    expect(active).toEqual(['node-help-security'])
  })
})
