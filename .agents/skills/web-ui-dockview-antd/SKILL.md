---
name: web-ui-dockview-antd
description: >-
  Construye o modifica interfaces gráficas web usando SIEMPRE Dockview como motor
  de layout (paneles acoplables, tabs arrastrables, grupos, paneles flotantes,
  popout, edge groups) y Ant Design v6 como sistema de componentes (tablas,
  formularios, modales, menús, tema claro/oscuro). Úsala cuando se cree o se
  modifique cualquier UI en React, Vue o TypeScript: workspaces tipo IDE,
  dashboards, editores, consolas, sidebars, inspectores, paneles de
  configuración; también al migrar Tabs/Splitter caseros a Dockview,
  componentes ad-hoc a antd, al implementar temas y persistencia de layout, y
  al revisar que un cambio visual no rompe tema, accesibilidad ni estado.
---

# Interfaces web con Dockview + Ant Design

Dos librerías con responsabilidades distintas. Confundirlas produce UIs que
parecen correctas y se rompen al arrastrar un panel o al cambiar a modo oscuro.

| Necesidad | Herramienta | Por qué |
|---|---|---|
| Ventanas, tabs, grupos, dividir, flotar, maximizar, popout, estado del layout | **Dockview** | Resuelve drag & drop, persistencia y geometría de paneles; AntD no lo hace |
| Controles: botones, inputs, tablas, modales, notificaciones, iconos, tokens de diseño | **Ant Design v6** | Componentes accesibles y con tema por tokens |
| Dividir dos cosas *dentro* de un panel | `Splitter` de AntD | Dockview ya está usado para el armazón; anidar docks complica el estado |
| Pestañas *dentro* de un panel (subsecciones de un formulario) | `Tabs` de AntD | Un tab de Dockview es una ventana, no una subsección |

Regla mental: **Dockview es el gestor de ventanas del sistema operativo;
Ant Design es el toolkit de widgets de cada aplicación.** No uses AntD `Tabs`
o `Splitter` para el layout global, y no metas un `DockviewReact` dentro de otro
salvo que el requisito sea explícitamente un dock anidado (`references/dockview-layouts.md`).

## Versiones de referencia (diciembre 2026)

| Paquete | Versión | Requisito |
|---|---|---|
| `antd` | 6.x | React >= 18; CSS variables activadas por defecto |
| `@ant-design/icons` | 6.x | Debe ir emparejado con antd 6 (icons 6 **no** funciona con antd 5) |
| `dockview-react` / `dockview-vue` / `dockview-angular` | 8.x | React 16.8–19; importar el CSS de la librería |
| `react` | 18 o 19 | antd 6 ya no soporta React 17 |

Antes de escribir código, comprueba lo instalado (`npm ls antd dockview-react`)
y no mezcles guías de v5: en v6 cambiaron props (`bordered` → `variant`,
`bodyStyle` → `styles.body`, `size="middle"` → `"medium"`, `visible` → `open`).
La tabla completa está en `references/antd-componentes.md`.

## Flujo de trabajo

### 1. Decide el escenario

- **Proyecto nuevo o prototipo**: copia `assets/scaffold-vite/` (Vite + React 19
  + TS + antd 6 + dockview 8, con puente de tema, registro de paneles,
  persistencia del layout, error boundary, tabs con icono, menú contextual y
  paneles de ejemplo). Está verificado con `tsc --noEmit` y `vite build`, y
  probado en Chromium en claro y oscuro. Adáptalo; no escribas el armazón desde
  cero: el scaffold codifica las decisiones que esta skill explica.
- **Proyecto existente con React/antd**: no reescribas. Introduce Dockview solo
  en la zona que deba ser un workspace y mantén el resto de la app intacta.
  Migra en pasos: (a) theme bridge, (b) un panel real, (c) persistencia.
- **Proyecto Vue 3 o Angular**: misma arquitectura; cambia el wrapper
  (`DockviewVue`, `dv-dockview`) y la forma de registrar componentes.
- **Modificación puntual** (un panel, un tab, un tema): lee solo la referencia
  que corresponda y respeta los contratos ya existentes del repo (registro de
  paneles, esquema de layout, tokens).
- **Pantalla sin paneles movibles** (formulario, kiosco, landing): no metas
  Dockview. Usa `Layout` y, si hace falta partir en dos, `Splitter` de antd.
  El coste de un docking manager no se justifica. El criterio está en
  `references/patrones-workspace.md`, sección "Cuándo no usar Dockview".

### 2. Armazón mínimo correcto

```tsx
import 'dockview-react/dist/styles/dockview.css';
import { DockviewReact, themeAbyss, type DockviewReadyEvent } from 'dockview-react';

<div style={{ width: '100%', height: '100%', minHeight: 0 }}>
  <DockviewReact
    theme={themeAbyss}                  // o className="dockview-theme-abyss"
    components={panelComponents}
    tabComponents={tabComponents}       // opcional: tabs con icono/badge/estado
    watermarkComponent={EmptyWorkspace}
    onReady={onReady}
  />
</div>
```

`onDidLayoutChange` no es una prop de `DockviewReact` (solo lo son `onReady`,
`onDidDrop` y `onWillDrop`). Se suscribe en el api. El retorno de `onReady` no
es un cleanup: guarda la suscripción y llama a `dispose()` al desmontar.

```tsx
const subs = useRef<Array<{ dispose: () => void }>>([]);
useEffect(() => () => subs.current.forEach((sub) => sub.dispose()), []);

function onReady(event: DockviewReadyEvent) {
  if (event.api.panels.length > 0) return;
  restoreLayout(event.api);
  subs.current = [event.api.onDidLayoutChange(() => scheduleSave(event.api))];
}
```

Tres decisiones que van en el mismo commit:

1. **Altura explícita en toda la cadena.** Dockview mide su contenedor. Si algún
   eslabón (`html → body → #root → <App> de antd → Layout → Content`) queda en
   `height: auto`, el dock mide 0 px y "no se ve nada" — el fallo más común y el
   más difícil de diagnosticar. Aplica `height: 100%` a cada nivel y
   `min-height: 0` a cada flex padre. Ojo: `#root > * { height: 100% }` cubre el
   `div` extra que añade `<App>` de antd.
2. **Registro tipado de paneles.** Un `Record<string, FC<IDockviewPanelProps<T>>>`
   con un tipo de `params` por panel. Nunca `component: string` suelto por el
   código: rompe el tipado y el autocompletado cuando crece.
3. **`onReady` idempotente.** En React 18/19 con StrictMode se ejecuta dos veces
   en desarrollo. Si creas paneles a mano, protege con
   `if (api.panels.length > 0) return;` o restaura desde JSON.

### 3. Conecta el tema (el paso que casi todo el mundo olvida)

Dockview y AntD tienen sistemas de tema independientes. Si solo aplicas uno,
las tab bars quedan con colores ajenos al resto de la app (típico: fondo
`abyss` con formularios claros).

**El error sutil**: declarar las variables `--dv-*` en `style` inline de un
wrapper **no funciona**, porque el tema de Dockview (`theme={themeAbyss}` o la
clase `dockview-theme-*`) declara esas mismas custom properties *en el propio
elemento del dock*, y esa declaración gana a la heredada. Hay que usar un
selector de mayor especificidad:

```css
/* src/layout/dockview-theme.css */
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
}
```

`--ant-*` existen si el `ConfigProvider` monta las variables en `:root`
(`cssVar: { key: 'root' }`) o si `hashed: false`; si no, usa `useToken()` en JS.
Marca el árbol con `data-app-theme="light|dark"` y deja que el algoritmo de
AntD mande: un solo interruptor mueve ambos sistemas. Verificado en Chromium
con antd 6.7.2 + dockview 8.11.1. Detalles y tokens por componente:
`references/antd-tokens-y-tema.md`.

### 4. Define el layout como dato, no como JSX

El layout inicial es un esquema serializable (y es exactamente lo que
`api.toJSON()` devuelve). Guárdalo versionado para poder migrar:

```ts
type StoredLayout = { schemaVersion: number; updatedAt: string; dockview: SerializedDockview };
```

Al restaurar: `api.fromJSON(layout)`, con `try/catch` y *fallback* al layout por
defecto si la versión no encaja. Persiste con debounce en
`onDidLayoutChange` (se dispara en cada píxel de arrastre), no en cada evento
de panel. Patrón completo, migraciones y almacenamiento:
`references/patrones-workspace.md`.

### 5. Contenido de cada panel

- Usa componentes antd para todo lo que haya dentro; nunca un `<div>` con
  estilos a mano si existe un componente (`Flex`, `Space`, `Typography`,
  `Card`, `Table`, `Form`).
- Un panel = una responsabilidad. El scroll va en el hijo (`overflow: auto` y
  `min-height: 0`), no con una altura fija en píxeles.
- Envuelve cada panel en un error boundary para que un fallo no tumbe el
  workspace entero.
- `renderer: 'always'` solo cuando el panel pierda estado al desmontarse
  (iframes, editores, reproductores, scroll crítico). Ojo: `always` mantiene
  animaciones y timers vivos en paneles ocultos, apágalos con
  `onDidVisibilityChange`.

## Errores que aparecen siempre

| Síntoma | Causa | Arreglo |
|---|---|---|
| El dock no se ve / 0 px | Contenedor sin altura, o flex sin `min-height: 0`, o el `<App>` de antd sin altura | `height: 100%` de `html` al `Content` + `#root > * { height: 100% }` |
| Paneles duplicados al arrancar | `onReady` ejecutado dos veces (StrictMode) | Guarda por `api.panels.length` o restaura solo desde JSON |
| Tabs con colores de otro tema | Variable `--dv-*` puesta inline en un wrapper | Declarar en CSS con selector `.dockview-theme-*` (§3) |
| Colores hardcodeados que no cambian con el tema | `color: '#fff'` en CSS/JSX | Tokens (`token.colorText`) o `var(--ant-color-text)` |
| Warnings de deprecación en consola | API de antd 5 | Consulta la tabla de `references/antd-componentes.md` |
| `Splitter`/`Tabs` anidados que pelean con el drag | Se usó AntD para el layout global | Dockview para el armazón; AntD solo dentro del panel |
| El layout guardado rompe tras un deploy | Estado sin versión ni validación | `schemaVersion` + fallback |
| Panel que se re-renderiza al arrastrar otro | Estado global suscrito en exceso | Selectores por panel; estado local en el panel |

## Comprobación antes de entregar

- [ ] `npm run build` y `tsc --noEmit` pasan; sin warnings de deprecación de antd en consola.
- [ ] La UI funciona a 1280×720, en ventana estrecha y con zoom del navegador al 150%.
- [ ] Claro y oscuro: ningún color hardcodeado, contraste legible en tabs inactivos.
- [ ] Teclado: se puede mover el foco, abrir/cerrar tabs y llegar a los controles principales (antd aporta foco visible; no lo anules con `outline: none`).
- [ ] Recargar la página conserva el layout; un layout corrupto cae al defecto.
- [ ] Cada panel sobrevive a un error propio (error boundary) y al cerrarse libera suscripciones.
- [ ] Cada panel declara su tipo de `params`. El registro no usa `any`.

## Referencias

Carga solo lo que necesites; cada archivo es autónomo.

| Archivo | Cuándo leerlo |
|---|---|
| `references/dockview-layouts.md` | API de Dockview: `addPanel` y posicionamiento, grupos, edge groups, floating, popout, maximize, tab groups, menús contextuales, watermark, render modes, serialización, eventos |
| `references/antd-componentes.md` | Catálogo y props de los componentes antd más usados en workspaces + **tabla de deprecaciones v5 → v6** |
| `references/antd-tokens-y-tema.md` | Capas de token (seed/map/alias), CSS variables de v6, `useToken`, tokens por componente, puente completo con Dockview, dark/compact, `ConfigProvider` |
| `references/patrones-workspace.md` | Arquitectura: registro de paneles, esquema y migración de layout, store, command palette, lazy loading, i18n, rendimiento, accesibilidad |
| `references/testing.md` | Vitest + RTL (mocks de `ResizeObserver`/`matchMedia`), Playwright para drag & drop y snapshots visuales |
| `scripts/scaffold.mjs` | Genera un panel nuevo (componente + entrada de registro + entrada de layout) en un proyecto existente |
| `scripts/check_antd_v6.py` | Linter de APIs deprecadas de antd v5 y de colores hardcodeados en JSX/CSS |
| `assets/scaffold-vite/` | App Vite + React 19 + antd 6 + dockview 8 lista para copiar y adaptar |

## Documentación viva

- Dockview: <https://dockview.dev/docs/overview/introduction> · referencia rápida <https://dockview.dev/llms-full.txt>
- Ant Design: <https://ant.design/components/overview> · migración v6 <https://ant.design/docs/react/migration-v6>
- Si un ejemplo de la web no compila, comprueba la versión: la doc pública
  refleja la última publicada, no necesariamente la del repo.
