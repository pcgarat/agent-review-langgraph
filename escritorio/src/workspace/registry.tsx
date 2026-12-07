import type { FC } from 'react'
import type { IDockviewPanelProps } from 'dockview-react'

import type { MenuId, SectionId } from '@/config/catalog'
import type { NodeId } from '@/config/nodes'
import { DeskPanel } from '@/panels/DeskPanel'
import { NodeHelpPanel } from '@/panels/NodeHelpPanel'
import { ContainerLogPanel } from '@/panels/ContainerLogPanel'
import { SectionNav } from '@/panels/SectionNav'
import { SettingsPanel } from '@/panels/SettingsPanel'
import { StackLogPanel } from '@/panels/StackLogPanel'

export type PanelParams =
  | {
      panel: MenuId | 'settings' | 'desk'
      menu?: MenuId
      /** Sección fija de una pestaña abierta aparte. Sin ella, la ficha sigue al menú. */
      section?: SectionId
    }
  | { panel: 'nodeHelp'; role: NodeId }
  | { panel: 'stackLog' }
  | { panel: 'containerLog'; service: string; nonce: number }

export const panelComponents = {
  sectionNav: SectionNav as FC<IDockviewPanelProps<PanelParams>>,
  settings: SettingsPanel as FC<IDockviewPanelProps<PanelParams>>,
  desk: DeskPanel as FC<IDockviewPanelProps<PanelParams>>,
  nodeHelp: NodeHelpPanel as FC<IDockviewPanelProps<PanelParams>>,
  stackLog: StackLogPanel as FC<IDockviewPanelProps<PanelParams>>,
  containerLog: ContainerLogPanel as FC<IDockviewPanelProps<PanelParams>>,
}

export const KNOWN_COMPONENTS: ReadonlySet<string> = new Set(Object.keys(panelComponents))
