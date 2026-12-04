# Patrones de arquitectura para un workspace Dockview + AntD

Este documento asume React + TypeScript; los patrones son trasladables a Vue
y Angular cambiando la mecánica de composición, no las ideas.

Índice: [Capas](#capas-y-propiedad-del-estado) · [Registro de paneles](#registro-de-paneles) ·
[Layout versionado](#layout-versionado) · [Estado](#estado-local-vs-global) ·
[Abrir paneles](#abrir-paneles-como-comando) · [Command palette](#command-palette) ·
[Lazy loading](#lazy-loading-de-paneles) · [Errores](#aislamiento-de-errores) ·
[Rendimiento](#rendimiento) · [Accesibilidad](#accesibilidad) ·
[Persistencia remota](#persistencia-remota) · [Cuándo NO usar Dockview](#cuándo-no-usar-dockview)

## Capas y propiedad del estado

```
UI de la app (antd Layout, header, breadcrumbs)
└── WorkspaceShell            ← tema + ConfigProvider + puente Dockview
    └── DockviewReact         ← geometría y ventanas (fuente de verdad: Dockview)
        └── PanelHost         ← error boundary + Suspense + toolbar común
            └── <PanelContent> ← datos de negocio (fuente de verdad: tu store/servidor)
```

Tres reglas que evitan el 80 % de los bugs:

1. **Dockview es dueño del layout.** No guardes `activePanelId`, tamaños ni
   orden en tu store como verdad primaria: son derivados de `api`. Como mucho,
   espeja el `activePanel` para la barra de estado, en un solo sitio.
2. **Tu store es dueño de los datos.** Dockview solo transporta `params`
   (identificadores), nunca objetos de negocio grandes: se serializan y pueden
   quedar obsoletos.
3. **El panel es dueño de su estado efímero** (formulario a medias, scroll,
   filtro local). Si lo subes al store global, cada arrastre de pestaña
   re-renderiza media app.

## Registro de paneles

Un único módulo que es el contrato entre "qué paneles existen" y "qué
componente los pinta".

```tsx
// src/workspace/registry.ts
import type { FC } from 'react';
import type { IDockviewPanelProps } from 'dockview-react';

export type PanelKind =
  | { kind: 'editor'; params: { fileId: string } }
  | { kind: 'table'; params: { resource: string; filter?: string } }
  | { kind: 'console'; params: { source: string } }
  | { kind: 'inspector'; params: { nodeId: string } };

export type PanelId = `editor:${string}` | `table:${string}` | 'console' | `inspector:${string}`;

export interface PanelDefinition<P> {
  component: string;                    // clave estable para Dockview
  title: (params: P) => string;
  icon?: FC;
  singleton?: boolean;
  render: FC<IDockviewPanelProps<P>>;
  makeId: (params: P) => PanelId;
}
```

Ventajas frente a un `Record<string, Component>` suelto:

- **Título y id derivados del mismo dato**: imposible abrir dos paneles con el
  mismo id o con títulos desincronizados.
- `singleton` documenta la intención (la consola es única; los ficheros no).
- El compilador te obliga a añadir `render` al añadir un tipo.

El registro de Dockview se construye una vez, con referencia estable:

```tsx
const components = useMemo(
  () => Object.fromEntries(OBJECTS.map((d) => [d.component, d.render])),
  [],
);
```

En Angular/Vue esto es crítico: un objeto nuevo en cada render recrea paneles.

## Layout versionado

```ts
export const LAYOUT_SCHEMA_VERSION = 3;

export type StoredLayout = {
  schemaVersion: number;
  updatedAt: string;
  dockview: SerializedDockview;
};
```

```ts
function loadLayout(api: DockviewApi, raw: string | null) {
  try {
    if (!raw) return applyDefaultLayout(api);
    const parsed = JSON.parse(raw) as StoredLayout;
    if (parsed.schemaVersion !== LAYOUT_SCHEMA_VERSION) {
      return applyDefaultLayout(api);  // o migrate(parsed)
    }
    api.fromJSON(parsed.dockview);
  } catch (err) {
    reportError(err);
    applyDefaultLayout(api);
  }
}
```

- **Migraciones explícitas** por versión (`1→2`, `2→3`) en vez de "que funcione
  lo que se pueda". Cuando elimines un tipo de panel, el layout viejo lo
  referenciará y `fromJSON` fallará o pintará un hueco.
- **Valida los `component`** del JSON contra el registro antes de restaurar y
  descarta paneles desconocidos (con `console.warn`, no en silencio).
- **Fallback siempre**: layout por defecto generado por código, no un JSON
  pegado a mano (que se desactualiza).
- El layout por defecto también es la mejor demo y el mejor test de humo.

Persistencia con debounce:

```ts
const save = useMemo(
  () =>
    debounce((api: DockviewApi) => {
      localStorage.setItem(KEY, JSON.stringify({
        schemaVersion: LAYOUT_SCHEMA_VERSION,
        updatedAt: new Date().toISOString(),
        dockview: api.toJSON(),
      }));
    }, 400),
  [],
);

useEffect(() => () => save.flush(), [save]);
```

`save.flush()` en el cleanup evita perder el último cambio al navegar.

## Estado local vs global

| Dato | Dónde vive | Motivo |
|---|---|---|
| Paneles abiertos, orden, geometría | Dockview (`api`) | Ya lo gestiona y lo serializa |
| Panel activo | Derivado de `api.activePanel` | Duplicarlo crea desincronización |
| Datos de dominio | Store (Zustand/Redux/React Query) | Fuente de verdad del negocio |
| Filtros, texto del formulario, scroll | Estado del panel | Efímero y local |
| Preferencias de tema/densidad | Store + localStorage | Global y persistente |
| Comandos disponibles | Registro estático + store de habilitación | Alimenta la palette |

Con Zustand, evita un único hook que devuelva todo el store: usa selectores.

```ts
const activeTab = useWorkspaceStore((s) => s.activeTab);        // re-render selectivo
```

Si un panel se re-renderiza cada vez que arrastras *otro* panel, casi siempre
es un selector demasiado ancho suscrito a `onDidLayoutChange`.

## Abrir paneles como comando

Centraliza la apertura: los paneles no se abren desde dentro de otro panel con
`api.addPanel` disperso.

```ts
// src/workspace/commands.ts
export function makeCommands(api: DockviewApi, deps: Deps): Command[] {
  return [
    {
      id: 'open.console',
      title: 'Abrir consola',
      shortcut: 'mod+j',
      run: () => openOrActivate(api, {
        id: 'console', component: 'console', title: 'Consola',
        position: { direction: 'below' },
      }),
    },
    {
      id: 'layout.reset',
      title: 'Restablecer layout',
      run: () => { api.clear(); deps.applyDefaultLayout(api); },
    },
    {
      id: 'layout.save',
      title: 'Guardar layout como…',
      run: () => deps.promptLayoutName(),
    },
  ];
}
```

Beneficio: la palette, el menú, los atajos y los botones de toolbar invocan
**la misma** función. Un solo sitio para permisos, telemetría y validaciones.

**Crítica al patrón event-bus**: es tentador crear un `EventEmitter` global para
"abrir panel desde cualquier sitio". Funciona, pero pierde tipos y hace
imposible saber quién abre qué. Prefiere un contexto React con funciones
tipadas (`useWorkspaceCommands()`), o un store de comandos. Reserva el bus para
integraciones externas (plugins, extensiones).

## Command palette

No hay componente en antd; composición mínima (~60 líneas):

```tsx
const [open, setOpen] = useState(false);
useHotkeys('mod+k', () => setOpen((v) => !v));

<Modal open={open} onCancel={() => setOpen(false)} footer={null}
       closable={false} destroyOnHidden width={560}>
  <Input autoFocus placeholder="Escribe un comando…" value={q} onChange={...} allowClear />
  <List
    size="small"
    dataSource={filtered}
    renderItem={(cmd) => (
      <List.Item onClick={() => { cmd.run(); setOpen(false); }} style={{ cursor: 'pointer' }}>
        <Flex gap="small" justify="space-between" style={{ width: '100%' }}>
          <span>{cmd.title}</span>
          {cmd.shortcut && <Kbd>{prettyShortcut(cmd.shortcut)}</Kbd>}
        </Flex>
      </List.Item>
    )}
  />
</Modal>
```

Detalles: `Enter` ejecuta el primero, `↑/↓` navegan, `Esc` cierra, el foco
vuelve al elemento previo (`focusTriggerAfterClose` por defecto en v6).

## Lazy loading de paneles

```tsx
const Editor = lazy(() => import('./panels/EditorPanel'));

const render: FC<IDockviewPanelProps<EditorParams>> = (props) => (
  <Suspense fallback={<PanelSkeleton />}>
    <ErrorBoundary panelId={props.api.id}>
      <Editor {...props} />
    </ErrorBoundary>
  </Suspense>
);
```

- Un editor pesado (Monaco, CodeMirror, PDF, gráficas) no debe cargarse hasta
  que se abre su primer panel.
- `Suspense` por panel, no global: si el global suspende, el dock entero
  parpadea.
- Con `renderer: 'onlyWhenVisible'`, al ocultar un tab se desmonta: combina
  `lazy` con `always` si el editor tarda en inicializar y el usuario cambia
  mucho de pestaña.

## Aislamiento de errores

```tsx
class ErrorBoundary extends React.Component<{ panelId: string; children: React.ReactNode },
                                           { error: Error | null }> {
  state = { error: null };
  static getDerivedStateFromError(error: Error) { return { error }; }
  componentDidCatch(error: Error, info: React.ErrorInfo) {
    reportPanelError(this.props.panelId, error, info.componentStack);
  }
  render() {
    if (!this.state.error) return this.props.children;
    return (
      <Result
        status="error"
        title="Este panel ha fallado"
        subTitle={this.state.error.message}
        extra={[
          <Button key="retry" onClick={() => this.setState({ error: null })}>Reintentar</Button>,
          <Button key="close" type="primary" onClick={() => closePanel(this.props.panelId)}>Cerrar panel</Button>,
        ]}
      />
    );
  }
}
```

Un error de un panel **nunca** debe tumbar el workspace. Si el error viene de
un panel y la app entera se va a blanco, falta este boundary.

## Rendimiento

| Problema | Causa habitual | Solución |
|---|---|---|
| Arrastrar una pestaña va a tirones | Suscripción al `onDidLayoutChange` con `setState` de algo grande | Debounce + selectores; guarda binaria, no re-render por evento |
| Todo el árbol se repinta al cambiar de tab | Estado en el padre del dock | Estado dentro del panel; memo por panel |
| Panel con tabla de 5000 filas lento | Sin virtualización | `Table virtual` + `scroll={{ y }}` numérico |
| Tema oscuro tarda | `useToken()` por fila | Variables CSS (`var(--ant-color-...)`) |
| Popout lento al abrir | Cargar el contenido dos veces | El popout mueve el DOM; no remontes estado global dentro |
| Primer render pesado | Dockview + antd + monaco en un bundle | `React.lazy`, `manualChunks` (vite), precarga del chunk probable |

Perfila con React DevTools "Highlight updates" mientras arrastras: si parpadea
todo el canvas, hay un `setState` global en un evento de layout.

Recomendación: **no** uses `renderer: 'always'` como varita mágica. Cada panel
oculto con `always` sigue ejecutando efectos, timers y animaciones. Úsalo con
criterio y pausa el trabajo con `onDidVisibilityChange`.

## Accesibilidad

- Dockview ya expone roles ARIA y navegación por teclado en las pestañas;
  **no** añadas `role="tab"` manualmente ni captura el `keydown` global sin
  excluir los campos de texto.
- Atajos: detecta `event.target` y salta si es `input`, `textarea`, `select` o
  `contenteditable`.
- Foco: al abrir un panel, mueve el foco a su contenedor (`api.setActive()`
  activa el panel, pero el foco DOM es cosa tuya).
- Contraste: tabs inactivos suelen fallar; usa `colorTextSecondary`, no
  `colorTextQuaternary` para texto legible.
- `Splitter` de antd soporta teclado en los divisores; si implementas uno a mano,
  replica ese comportamiento (`aria-orientation`, flechas, Home/End).

## Persistencia remota

Cuando el layout debe viajar entre máquinas:

| Decisión | Recomendación |
|---|---|
| Formato | `SerializedDockview` + `schemaVersion` |
| Validación | Zod/valibot del sobre (no del layout interno completo) |
| Conflicto | Última escritura gana + `updatedAt`; nunca merge de geometría |
| Tamaño | Un layout serializado ronda 2–10 KB; no lo metas en un JWT |
| Paneles dinámicos | Guarda solo ids; los datos se recargan al restaurar |
| Paneles obsoletos | Filtra `component` desconocidos antes de `fromJSON` |
| Multi-ventana | Cada popout serializa su propio grupo; cuidado con duplicar |

Si el backend rechaza un layout corrupto, el cliente **debe** degradar al
layout por defecto y avisar con un `message.warning`, no quedarse en blanco.

## Cuándo NO usar Dockview

Sé crítico: un docking manager añade complejidad real (geometría, estado,
DnD, a11y). No lo metas si:

- La app tiene **una sola pantalla sin paneles movibles** → `Layout` + `Splitter`.
- El layout es **estático por diseño** (kiosco, formulario, onboarding) → antd
  `Layout`/`Grid`.
- El usuario final **no necesita reorganizar** nada; entonces Dockview es coste
  sin beneficio (y sus tabs arrastrables confunden).
- Necesitas tabs de navegación de primer nivel (una app de páginas) → router +
  `Menu`, no paneles.

Úsalo cuando: el usuario trabaja con varias vistas simultáneas, quiere
dividir/flotar/cerrar, el estado del workspace sobrevive a la sesión, o el
producto es una herramienta tipo IDE/dashboard operativo.

Alternativa intermedia muy razonable: **`Splitter` de antd** con 2–3 zonas
fijas y persistencia de tamaños. Es un 10 % del coste de Dockview y cubre
muchos dashboards. Solo escala a Dockview cuando aparezcan pestañas, cierre de
paneles o flotantes.
