import { createContext, useContext, type ReactNode } from 'react'

import type { HelpTarget } from '@/help/helpApi'

export interface HelpOpener {
  /** Abre la ayuda en una página concreta. */
  open: (target: HelpTarget) => void
  /** Abre la ayuda de la pantalla que tiene el foco (el botón y F1). */
  openForActive: () => void
}

const noop: HelpOpener = { open: () => {}, openForActive: () => {} }

const HelpContext = createContext<HelpOpener>(noop)

export function HelpProvider({ value, children }: { value: HelpOpener; children: ReactNode }) {
  return <HelpContext.Provider value={value}>{children}</HelpContext.Provider>
}

export function useHelp(): HelpOpener {
  return useContext(HelpContext)
}
