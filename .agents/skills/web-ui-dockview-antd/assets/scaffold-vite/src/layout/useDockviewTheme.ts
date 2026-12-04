import { theme } from 'antd';
import { useMemo } from 'react';

/**
 * Marca el subárbol para el puente de tema (ver `dockview-theme.css`).
 * Las variables `--dv-*` se declaran en CSS, no inline: dockview declara las
 * suyas en el propio elemento del dock y ganaría a una heredada del wrapper.
 */
export function useDockviewThemeVars(dark: boolean): React.CSSProperties {
  const { token } = theme.useToken();

  return useMemo(
    () => ({
      height: '100%',
      minHeight: 0,
      colorScheme: dark ? 'dark' : 'light',
      // Evita que el fondo del root parpadee entre temas antes de pintar paneles.
      background: token.colorBgLayout,
    }),
    [dark, token.colorBgLayout],
  ) as React.CSSProperties;
}
