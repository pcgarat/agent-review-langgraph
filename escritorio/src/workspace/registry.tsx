import type { FC } from 'react'
import type { IDockviewPanelProps } from 'dockview-react'

import type { MenuId } from '@/config/catalog'
import { DeskPanel } from '@/panels/DeskPanel'
import { SectionNav } from '@/panels/SectionNav'
import { SettingsPanel } from '@/panels/SettingsPanel'

export interface PanelParams {
  panel: MenuId | 'settings' | 'desk'
  menu?: MenuId
}

export const panelComponents = {
  sectionNav: SectionNav as FC<IDockviewPanelProps<PanelParams>>,
  settings: SettingsPanel as FC<IDockviewPanelProps<PanelParams>>,
  desk: DeskPanel as FC<IDockviewPanelProps<PanelParams>>,
}

export const KNOWN_COMPONENTS: ReadonlySet<string> = new Set(Object.keys(panelComponents))
