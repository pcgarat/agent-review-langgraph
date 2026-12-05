import type { IDockviewPanelProps } from 'dockview-react'

import { NodeHelp } from '@/config/NodeHelp'
import type { PanelParams } from '@/workspace/registry'

export function NodeHelpPanel({ api, params }: IDockviewPanelProps<PanelParams>) {
  if (params.panel !== 'nodeHelp') return null
  return (
    <div className="panel-scroll">
      <NodeHelp role={params.role} onBack={() => api.close()} />
    </div>
  )
}
