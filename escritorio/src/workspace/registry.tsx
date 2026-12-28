import type { FC } from 'react'
import type { IDockviewPanelProps } from 'dockview-react'

import type { MenuId, SectionId } from '@/config/catalog'
import type { NodeId } from '@/config/nodes'
import type { HelpTarget } from '@/help/helpApi'
import { HelpPanel } from '@/help/HelpPanel'
import { AnalystCard } from '@/panels/desk/AnalystCard'
import { BandejaNav } from '@/panels/desk/BandejaNav'
import { CandidateCard } from '@/panels/desk/CandidateCard'
import { DecisionCard } from '@/panels/desk/DecisionCard'
import { EvalCard } from '@/panels/desk/EvalCard'
import { EvalNav } from '@/panels/desk/EvalNav'
import { GoldsetCard } from '@/panels/desk/GoldsetCard'
import { LaunchCard } from '@/panels/desk/LaunchCard'
import { LaunchNav } from '@/panels/desk/LaunchNav'
import { ReviewCard } from '@/panels/desk/ReviewCard'
import { ReviewsNav } from '@/panels/desk/ReviewsNav'
import { NodeHelpPanel } from '@/panels/NodeHelpPanel'
import { ContainerLogPanel } from '@/panels/ContainerLogPanel'
import { SectionNav } from '@/panels/SectionNav'
import { SettingsPanel } from '@/panels/SettingsPanel'
import { StackLogPanel } from '@/panels/StackLogPanel'

export type PanelParams =
  | {
      panel: MenuId | 'settings'
      menu?: MenuId
      /** Sección fija de una pestaña abierta aparte. Sin ella, la ficha sigue al menú. */
      section?: SectionId
    }
  | { panel: 'nodeHelp'; role: NodeId }
  | { panel: 'stackLog' }
  | { panel: 'containerLog'; service: string; nonce: number }
  | { panel: 'lanzar' | 'reviews' | 'evaluaciones' | 'bandeja' | 'launch' | 'decision' }
  | { panel: 'eval'; runId: string }
  | { panel: 'goldset' }
  | { panel: 'candidate'; candidateId: string }
  /** El analista (090): sin `sessionId`, la lista de sesiones. */
  | { panel: 'analyst'; sessionId?: string }
  /** La ayuda (084). `nonce` distingue dos peticiones de la misma página. */
  | { panel: 'help'; target: HelpTarget; nonce: number }
  | {
      panel: 'review'
      /** Clave de la pestaña extra `review:<clave>`. La ficha principal no la lleva. */
      reviewKey?: string
    }

export const panelComponents = {
  sectionNav: SectionNav as FC<IDockviewPanelProps<PanelParams>>,
  settings: SettingsPanel as FC<IDockviewPanelProps<PanelParams>>,
  launchNav: LaunchNav as FC<IDockviewPanelProps<PanelParams>>,
  reviewsNav: ReviewsNav as FC<IDockviewPanelProps<PanelParams>>,
  evalNav: EvalNav as FC<IDockviewPanelProps<PanelParams>>,
  eval: EvalCard as FC<IDockviewPanelProps<PanelParams>>,
  goldset: GoldsetCard as FC<IDockviewPanelProps<PanelParams>>,
  candidate: CandidateCard as FC<IDockviewPanelProps<PanelParams>>,
  analyst: AnalystCard as FC<IDockviewPanelProps<PanelParams>>,
  bandejaNav: BandejaNav as FC<IDockviewPanelProps<PanelParams>>,
  launch: LaunchCard as FC<IDockviewPanelProps<PanelParams>>,
  review: ReviewCard as FC<IDockviewPanelProps<PanelParams>>,
  decision: DecisionCard as FC<IDockviewPanelProps<PanelParams>>,
  nodeHelp: NodeHelpPanel as FC<IDockviewPanelProps<PanelParams>>,
  stackLog: StackLogPanel as FC<IDockviewPanelProps<PanelParams>>,
  containerLog: ContainerLogPanel as FC<IDockviewPanelProps<PanelParams>>,
  help: HelpPanel as FC<IDockviewPanelProps<PanelParams>>,
}

export const KNOWN_COMPONENTS: ReadonlySet<string> = new Set(Object.keys(panelComponents))
