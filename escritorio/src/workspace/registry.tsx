import type { FC } from 'react'
import type { IDockviewPanelProps } from 'dockview-react'

import { DeskPanel } from '@/panels/DeskPanel'
import { SectionsPanel } from '@/panels/SectionsPanel'
import { SettingsPanel } from '@/panels/SettingsPanel'

export interface PanelParams {
  panel: 'sections' | 'settings' | 'desk'
}

export const panelComponents = {
  sections: SectionsPanel as FC<IDockviewPanelProps<PanelParams>>,
  settings: SettingsPanel as FC<IDockviewPanelProps<PanelParams>>,
  desk: DeskPanel as FC<IDockviewPanelProps<PanelParams>>,
}

export const KNOWN_COMPONENTS: ReadonlySet<string> = new Set(Object.keys(panelComponents))
