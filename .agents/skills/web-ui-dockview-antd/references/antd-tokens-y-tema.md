# Ant Design v6 · tokens, tema y puente con Dockview

Índice: [Tres capas](#las-tres-capas-de-token) · [ConfigProvider](#configprovider) ·
[Algoritmos](#algoritmos-y-modo-oscuro) · [CSS variables](#css-variables-de-v6) ·
[useToken](#usetoken-y-consumo-en-js) · [Tokens por componente](#tokens-por-componente) ·
[Puente con Dockview](#puente-con-dockview) · [Persistencia del tema](#persistencia-y-preferencias) ·
[Anti-patrones](#anti-patrones)

## Las tres capas de token

```
Seed Token  →  (algoritmo)  →  Map Token  →  Alias Token  →  CSS var  →  componente
```

| Capa | Ejemplos | Cuándo tocarla |
|---|---|---|
| **Seed** (`theme.token`) | `colorPrimary`, `borderRadius`, `fontSize`, `controlHeight`, `fontFamily`, `colorBgBase`, `colorTextBase`, `motion` | Casi siempre: define tu marca aquí |
| **Map** | `colorPrimaryBg`, `colorPrimaryHover`, `colorTextSecondary` | Rara vez a mano; derívalas con `algorithm` |
| **Alias** | `colorBgContainer`, `colorBgLayout`, `colorBorder`, `colorFillAlter`, `colorText`, `colorTextTertiary`, `colorBorderSecondary` | Es lo que consumes en tus estilos |

Regla: toca **Seed** para la identidad y consume **Alias** en el código. Si
escribes `colorPrimaryHover` a mano rompes la relación de degradado del
algoritmo; usa `algorithm` o deja que se derive.

`colorBgBase` y `colorTextBase` son seeds de derivación: **no los uses
directamente** en estilos (docs de antd lo dicen explícitamente). Usa
`colorBgContainer` / `colorText`.

## ConfigProvider

```tsx
import { ConfigProvider, theme } from 'antd';

const themeConfig = {
  algorithm: theme.defaultAlgorithm,
  token: { colorPrimary: '#2563eb', borderRadius: 8, fontSize: 14 },
  components: { Table: { headerBg: 'transparent' }, Layout: { headerHeight: 48 } },
  cssVar: { prefix: 'app' },   // opcional; por defecto 'ant'
  hashed: true,
};

<ConfigProvider theme={themeConfig} locale={esES} componentSize="middle">
  <App>{children}</App>
</ConfigProvider>
```

- `inherit: false` corta la herencia del `ConfigProvider` padre (útil en
  popouts o micro-frontends).
- Nesting: un `ConfigProvider` interno puede cambiar solo una parte del árbol.
  Es la técnica para que un panel tenga tema "compact" dentro de un workspace normal.
- `componentSize` global (`small | middle | large`) es la palanca rápida para
  densificar un workspace; respeta `size` de cada componente si lo defines.

## Algoritmos y modo oscuro

```ts
import { theme } from 'antd';

const { defaultAlgorithm, darkAlgorithm, compactAlgorithm } = theme;

const light = { algorithm: defaultAlgorithm };
const dark = { algorithm: darkAlgorithm };
const dense = { algorithm: [defaultAlgorithm, compactAlgorithm] }; // se aplican en orden
```

- `darkAlgorithm` **no** hereda de un tema claro: cambia los Map Tokens. Si fijas
  `colorBgBase` a mano en ambos modos, suele salir mal; deja que el algoritmo mande.
- `compactAlgorithm` reduce `controlHeight`, paddings y márgenes: ideal para
  paneles de datos densos.
- Un interruptor de tema:

```tsx
const [mode, setMode] = useState<'light' | 'dark'>('dark');
const algorithm = mode === 'dark' ? theme.darkAlgorithm : theme.defaultAlgorithm;
```

No dupliques componentes por tema: re-renderiza el árbol con un nuevo
`ConfigProvider`. Cambiar solo el algoritmo es barato; **remontar** el árbol, no.

## CSS variables de v6

v6 genera variables CSS con el prefijo de `cssVar.prefix` (por defecto `ant`)
a partir de los Alias Tokens, en kebab-case:

| Token | CSS variable |
|---|---|
| `colorPrimary` | `var(--ant-color-primary)` |
| `colorBgContainer` | `var(--ant-color-bg-container)` |
| `colorBgLayout` | `var(--ant-color-bg-layout)` |
| `colorText` | `var(--ant-color-text)` |
| `colorTextSecondary` | `var(--ant-color-text-secondary)` |
| `colorTextTertiary` | `var(--ant-color-text-tertiary)` |
| `colorBorder` | `var(--ant-color-border)` |
| `colorBorderSecondary` | `var(--ant-color-border-secondary)` |
| `colorFillAlter` | `var(--ant-color-fill-alter)` |
| `borderRadius` | `var(--ant-border-radius)` |
| `fontFamily` | `var(--ant-font-family)` |

Preferir variables CSS en hojas de estilo evita re-render por `useToken` en
listas grandes. Si usas un prefijo custom (`cssVar: { prefix: 'app' }`), las
variables pasan a ser `var(--app-color-primary)` — **encapsula el nombre en una
constante** para no romperlo al cambiar la configuración.

Peculiaridad de v6: las variables se emiten dentro de un selector hasheado
(`.css-var-xxxx`). Para consumirlas en CSS global (p. ej. `app.css`) necesitas
que estén en `:root`: `cssVar: { key: 'root' }` y/o `hashed: false`. Elige una
de las dos y documenta el porqué.

## useToken y consumo en JS

```tsx
import { theme } from 'antd';

const { token } = theme.useToken();
// token.colorPrimary, token.colorBgContainer, ...

const gradient = `linear-gradient(90deg, ${token.colorPrimary}, ${token.colorPrimaryBorder})`;
```

- En un componente suelto, `useToken` es cómodo.
- Para un objeto de estilos derivado en muchos sitios, memoiza:
  `const styles = useMemo(() => makeStyles(token), [token])`.
- Fuera de React: `theme.getDesignToken(config)` devuelve los tokens estáticos.

## Tokens por componente

```tsx
components: {
  Table: { headerBg: 'transparent', rowHoverBg: 'var(--ant-color-fill-alter)' },
  Modal: { contentBg: 'var(--ant-color-bg-elevated)' },
  Button: { primaryShadow: 'none' },
  Menu: { itemSelectedBg: 'var(--ant-color-primary-bg)' },
}
```

- Los tokens de componente son una mezcla de tokens propios + alias; el
  componente los aplica a sus semánticas (`classNames`/`styles`).
- `algorithm: false` (por defecto en componente) significa que solo sobrescribe,
  no recalcula la paleta. Con `algorithm: true` recalcula igual que el global.
- Si un token no llega a donde quieres, el camino correcto es `styles`/`classNames`
  semánticos del componente, no un selector `.ant-xxx`.

## Puente con Dockview

Ninguno de los dos sabe del otro. El puente que funciona es CSS, no un `style`
inline.

El tema de Dockview (`theme={themeAbyss}` o la clase `dockview-theme-*`)
declara `--dv-*` **en el propio elemento del dock**. Una custom property
heredada desde un wrapper pierde: la declaración del elemento gana a la
herencia. Por eso hay que sobreescribirlas con un selector más específico, y
leer `--ant-*`, que AntD publica en `:root` con `cssVar: { key: 'root' }` y
`hashed: false`.

```css
[data-app-theme] .dockview-theme-abyss,
[data-app-theme] .dockview-theme-light {
  --dv-group-view-background-color: var(--ant-color-bg-container);
  --dv-background-color: var(--ant-color-bg-layout);
  --dv-tabs-and-actions-container-background-color: var(--ant-color-fill-alter);
  --dv-activegroup-visiblepanel-tab-background-color: var(--ant-color-bg-container);
  --dv-activegroup-visiblepanel-tab-color: var(--ant-color-text);
  --dv-activegroup-hiddenpanel-tab-color: var(--ant-color-text-secondary);
  --dv-inactivegroup-visiblepanel-tab-background-color: var(--ant-color-fill-alter);
  --dv-inactivegroup-hiddenpanel-tab-color: var(--ant-color-text-tertiary);
  --dv-tab-divider-color: var(--ant-color-border-secondary);
  --dv-separator-border: var(--ant-color-border-secondary);
  --dv-active-sash-color: var(--ant-color-primary);
  --dv-icon-hover-background-color: var(--ant-color-fill-secondary);
  --dv-floating-box-shadow: var(--ant-box-shadow-secondary);
}
```

```tsx
<div data-app-theme={dark ? 'dark' : 'light'} style={{ height: '100%', minHeight: 0 }}>
  <DockviewReact theme={{ ...(dark ? themeAbyss : themeLight), colorScheme: dark ? 'dark' : 'light' }} />
</div>
```

Detalles que importan:

1. **Altura y `minHeight: 0`** en el wrapper: es el contenedor que mide Dockview.
   `<App>` de antd mete un `div` extra; sin `height: 100%` en `#root > *` el
   dock mide 0 px.
2. **`colorScheme` en el objeto `theme`** adapta scrollbars y controles nativos.
   No sustituye a las variables CSS de arriba.
3. **No detectes el modo comparando `token.colorBgBase === '#fff'`.** Ese seed
   no es el fondo que pinta la UI, y en oscuro no tiene por qué cambiar.
4. **Popouts**: la otra ventana no hereda este CSS ni el `ConfigProvider`.
   Envuelve el contenido del popout en su propio provider, o no ofrezcas popout
   hasta hacerlo.

Comprobación visual rápida: alterna claro/oscuro y verifica las cuatro
combinaciones de tab (grupo activo/inactivo × tab visible/oculta). Casi todos
los fallos de integración aparecen en `inactive group + hidden tab`.

## Persistencia y preferencias

```ts
type ThemePrefs = { mode: 'light' | 'dark' | 'system'; density: 'comfortable' | 'compact' };
```

- `mode: 'system'` → `window.matchMedia('(prefers-color-scheme: dark)')` con
  listener (y mock en tests).
- Guarda en `localStorage` por usuario; aplica **antes** del primer paint
  (script inline o estado inicial) para evitar el flash claro→oscuro.
- El layout de Dockview y las prefs de tema son independientes: no los mezcles
  en la misma clave.

## Anti-patrones

| Anti-patrón | Consecuencia | Alternativa |
|---|---|---|
| `color: '#fff'`, `background: '#1e1e1e'` en JSX/CSS | Se rompe en el tema opuesto | `token.colorText` / `var(--ant-color-text)` |
| Sobrescribir `.ant-tabs-tab-active { ... }` | Frágil tras cambios de DOM de v6 | `components.Tabs.*` o `classNames`/`styles` |
| Fijar `colorBgBase` en ambos modos a mano | Algoritmo incoherente (bordes, hover) | Solo seed de marca; modo por `algorithm` |
| `useToken()` en cada fila de una tabla | Re-render masivo al cambiar tema | Variables CSS o estilos memoizados arriba |
| `--dv-*` en el `style` de un wrapper | El tema de Dockview las declara en el dock y gana | Selector CSS más específico, leyendo `var(--ant-*)` |
| Dos sistemas de tema sin puente | Tabs de Dockview con colores ajenos | Puente CSS de arriba |
| Tema en `style` inline del `<body>` manipulado a mano | Pelea con ConfigProvider y SSR | Estado React + ConfigProvider |
| `!important` para ganar a antd | Deuda infinita | `styles` semánticos o mayor especificidad controlada |
