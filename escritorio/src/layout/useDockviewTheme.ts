import { theme } from 'antd'
import { useMemo, type CSSProperties } from 'react'

/** Marca el subárbol. Las variables `--dv-*` viven en CSS, no inline. */
export function useDockviewThemeVars(dark: boolean): CSSProperties {
  const { token } = theme.useToken()
  return useMemo(
    () => ({
      height: '100%',
      minHeight: 0,
      colorScheme: dark ? 'dark' : 'light',
      background: token.colorBgLayout,
    }),
    [dark, token.colorBgLayout],
  )
}
