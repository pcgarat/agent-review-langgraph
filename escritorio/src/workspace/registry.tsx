import type { FC } from 'react'
import type { IDockviewPanelProps } from 'dockview-react'

import type { NodeId } from '@/config/nodes'
import { DeskPanel } from '@/panels/DeskPanel'
import { NodeHelpPanel } from '@/panels/NodeHelpPanel'
import { SectionsPanel } from '@/panels/SectionsPanel'
import { SettingsPanel } from '@/panels/SettingsPanel'

export type PanelParams =
  | { panel: 'sections' | 'settings' | 'desk' }
  | { panel: 'nodeHelp'; role: NodeId }

export const panelComponents = {
  sections: SectionsPanel as FC<IDockviewPanelProps<PanelParams>>,
  settings: SettingsPanel as FC<IDockviewPanelProps<PanelParams>>,
  desk: DeskPanel as FC<IDockviewPanelProps<PanelParams>>,
  nodeHelp: NodeHelpPanel as FC<IDockviewPanelProps<PanelParams>>,
}

export const KNOWN_COMPONENTS: ReadonlySet<string> = new Set(Object.keys(panelComponents))
