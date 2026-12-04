import { createContext, useContext, type ReactNode } from 'react'

export type Area = 'config' | 'desk'

const FocusContext = createContext<(area: Area) => void>(() => {})

export function FocusProvider({ focus, children }: { focus: (area: Area) => void; children: ReactNode }) {
  return <FocusContext.Provider value={focus}>{children}</FocusContext.Provider>
}

export function useFocusArea(): (area: Area) => void {
  return useContext(FocusContext)
}
