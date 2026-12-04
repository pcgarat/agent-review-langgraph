# Dockview 8 · referencia de layouts

Motor de acoplamiento (docking) con **cero dependencias**. Paquetes:
`dockview-react`, `dockview-vue`, `dockview-angular`, `dockview` (TS puro),
`dockview-core` (motor).

Índice: [Instalación](#instalación) · [Conceptos](#conceptos) · [addPanel](#addpanel) ·
[Grupos](#grupos) · [Edge groups](#edge-groups) · [Floating](#grupos-flotantes) ·
[Popout](#popout) · [Maximize](#maximizar) · [Tab groups](#tab-groups) ·
[Menús contextuales](#menús-contextuales) · [Watermark](#watermark-y-grupos-vacíos) ·
[Render modes](#modos-de-renderizado) · [Estado](#serialización-y-estado) ·
[Eventos](#eventos) · [Temas](#temas) · [Vue/Angular](#vue-3-y-angular) ·
[Enterprise](#qué-es-de-pago)

## Instalación

```bash
npm install dockview-react          # React 16.8 – 19 (peer dep)
npm install dockview-vue           # Vue 3
npm install dockview-angular       # Angular
npm install dockview               # TypeScript puro (re-exporta core)
```

El CSS **es obligatorio** y va una sola vez en el entrypoint:

```ts
import 'dockview-react/dist/styles/dockview.css';
```

Sin ese import el layout funciona pero se ve sin estilos (los paneles aparecen
en flujo, sin tabs ni sashes). Es el fallo de instalación más común.

## Conceptos

| Término | Qué es |
|---|---|
| **Dockview** | Contenedor raíz; mantiene la geometría, el drag & drop y el estado |
| **Group** (`DockviewGroupPanel`) | Contenedor con tab bar que aloja uno o varios paneles |
| **Panel** (`DockviewPanel`) | Una unidad de contenido, registrada con un nombre de `component` |
| **Content renderer** | El componente que se dibuja dentro del panel |
| **Tab renderer** | El componente del encabezado de la pestaña |
| **Edge group** | Grupo fijado a un borde del layout (sidebar tipo VS Code) |
| **Floating group** | Grupo flotante sobre la rejilla, con título arrastrable |
| **Popout group** | Grupo movido a una ventana del navegador separada |

Un panel siempre vive dentro de un grupo. "Mover un panel" puede significar
reordenar dentro del grupo, moverlo a otro grupo o crear un grupo nuevo.

## addPanel

```ts
const api = event.api; // DockviewApi
const panel = api.addPanel({
  id: 'panel-1',                  // único en toda la instancia
  component: 'myComponent',       // clave del registro `components`
  title: 'Panel 1',               // opcional; si falta se usa el id
  tabComponent: 'myTab',          // opcional; requiere `tabComponents`
  params: { fileId: 'src/app.ts' },// se pasa al panel y al tab
  inactive: true,                 // no activarlo automáticamente
  renderer: 'onlyWhenVisible',    // o 'always'
  position: { referencePanel: 'panel-0', direction: 'right' },
  initialWidth: 320, initialHeight: 400,
  minimumWidth: 200, maximumWidth: 900,
  minimumHeight: 100, maximumHeight: 1200,
  floating: true,                 // o { position: { left: 40, top: 40 }, width: 480, height: 320 }
  index: 2,                       // posición dentro del grupo
});
```

### Direcciones y referencias

`direction`: `'within' | 'left' | 'right' | 'above' | 'below'`.

| Referencia | Efecto |
|---|---|
| `referencePanel: 'id' \| panel` | Relativo a ese panel (mismo grupo o nuevo grupo según dirección) |
| `referenceGroup: 'id' \| group` | Relativo a ese grupo completo |
| *(ninguna)* | Se coloca en el borde del contenedor según `direction`, o dentro del grupo activo con `'within'` |

`'within'` añade el panel como otra pestaña del grupo destino; el resto crea
una división.

### Imprescindible: ids estables

El `id` se usa para restaurar layout, para `getPanel(id)` y para enlazar
acciones (abrir fichero X → activar panel X). Genera ids deterministas
(`file:${path}`, `console`, `inspector:${nodeId}`), nunca aleatorios: un
`uuid()` por render duplica paneles y rompe la restauración.

Helpers de apertura idempotente:

```ts
export function openOrActivate(api: DockviewApi, options: AddPanelOptions) {
  const existing = api.getPanel(options.id);
  if (existing) {
    if (existing.api.isActive) return existing;
    existing.api.setActive();
    return existing;
  }
  return api.addPanel(options);
}
```

## Grupos

```ts
const group = api.addGroup({ id: 'grp-right', direction: 'right', referenceGroup: 'grp-main' });
api.removeGroup(group);          // elimina el grupo y sus paneles
api.closeAllGroups();
api.getGroup(id);

group.api.setSize({ width: 360 });
group.api.isMaximized(); group.api.isActive;
group.header.hidden = true;      // ocultar la tab bar de ese grupo
group.api.location;              // { type: 'grid' | 'floating' | 'popout' | 'edge', ... }
```

Restricciones útiles: `minimumWidth`/`maximumWidth`/`minimumHeight`/`maximumHeight`
se persisten con el layout, pero pueden ignorarse para evitar desbordes si el
espacio disponible no las admite. Diseña la UI para que siga siendo usable en
el límite inferior.

### Opciones globales relevantes

```ts
createDockview(el, {
  defaultRenderer: 'onlyWhenVisible',  // o 'always'
  closeEmptyGroups: true,
  noPanelsOverlay: 'watermark',        // o 'emptyGroup'
  hideBorders: false,
  theme: themeAbyss,
  floatingGroupBounds: 'boundedWithinViewport',
  floatingGroupDragHandle: 'titlebar',
  dndStrategy: 'pointer',              // resolución de backend DnD: api.dndCapabilities
  transformFloatingGroupDrag: ({ proposed }) => ({  // snapping de flotantes
    top: Math.round(proposed.top / 8) * 8,
    left: Math.round(proposed.left / 8) * 8,
  }),
});
```

## Edge groups

Paneles fijados a `'left' | 'right' | 'top' | 'bottom'`. Ideal para explorer,
outline, problemas, terminal colapsable.

```ts
const left = api.addEdgeGroup('left', {
  id: 'grp-explorer',
  initialSize: 260,
  minimumSize: 180,
  collapsedSize: 35,
});
api.addPanel({ id: 'explorer', component: 'Explorer', title: 'Explorer',
  position: { referenceGroup: left.id } });

api.getEdgeGroup('left')?.collapse();
api.getEdgeGroup('left')?.expand();
api.setEdgeGroupVisible('bottom', false);
```

- `addEdgeGroup` **lanza** si ya existe un grupo en esa posición.
- Al quedarse sin paneles se colapsa automáticamente.
- No se pueden maximizar ni convertir en floating/popout.
- `fromJSON` recrea los edge groups presentes en el estado, sin llamar a
  `addEdgeGroup` antes.
- `autoHide: true` da el comportamiento "tool window" acoplable.

## Grupos flotantes

Útiles para paletas de herramientas e inspectores que deben quedar visibles
por encima del layout.

```ts
api.addPanel({ id: 'palette', component: 'Palette', floating: {
  position: { left: 80, top: 80 }, width: 320, height: 420,
}});
api.addFloatingGroup(existingPanelOrGroup, { position: { left: 200, top: 120 } });
```

- Un contenedor flotante aloja su propio layout anidado (puede tener varios grupos).
- `floatingGroupBounds`: `'boundedWithinViewport'` o
  `{ minimumWidthWithinViewport, minimumHeightWithinViewport }` (por defecto 100 px).
- `floatingGroupDragHandle: 'titlebar'` añade una barra de arrastre dedicada;
  `shift` + arrastrar (o long-press en táctil) lo reacopla a la rejilla.
- Los grupos flotantes **no se pueden maximizar**.
- `hasFloatingGroups`, `getFloatingGroups()`, `api.onDidAddFloatingGroup`.

## Popout

Mueve un grupo a una ventana del navegador. Requiere que el navegador permita
ventanas emergentes; si el usuario las bloquea se dispara
`onDidOpenPopoutWindowFail`.

```ts
api.addPopoutGroup(groupOrPanel, { position: { left: 100, top: 100 }, width: 800, height: 600 });
api.getPopouts();
api.onDidOpenPopoutWindowFail((e) => notify.error({ title: 'Ventana bloqueada', description: e.message }));
```

Diseña siempre con fallback: si el popout falla, el panel debe seguir usable
en la ventana principal (no dejes estado huérfano). El contenido del popout se
renderiza en otra ventana: no asumas que tiene tus providers de React; envuelve
con un `ConfigProvider` propio si haces theming.

## Maximizar

```ts
api.maximizeGroup(panel);      // acepta panel o grupo
api.exitMaximizedGroup();
api.hasMaximizedGroup();
```

No aplica a grupos edge, floating ni popout. Al maximizar, el resto del layout
permanece montado: no reinicies datos ni dispares fetches por este evento.

## Tab groups

Organización visual de pestañas dentro de un mismo grupo, con chip y color.

```ts
const tg = api.createTabGroup({ id: 'tg-backend', label: 'Backend', color: 'blue' });
// asignar paneles al tab group: ver opciones de addPanel/tabComponent del paquete
api.dissolveTabGroup({ groupId, tabGroupId });
api.onDidCreateTabGroup(...); api.onDidTabGroupChange(...);
```

Menú de chip por defecto: `'rename'`, `'colorPicker'`, `'collapse'`, `'close'`.
Buen patrón cuando el workspace agrupa por dominio (Frontend / Backend / Infra)
y no quieres tres docks separados.

## Menús contextuales

Opt-in: sin builder no hay menú (se muestra el menú nativo del navegador).

```tsx
<DockviewReact
  getTabContextMenuItems={({ panel, api }) => [
    'close', 'closeOthers', 'separator', 'maximize', 'float', 'popout', 'separator',
    { label: 'Copiar id', action: () => navigator.clipboard.writeText(panel.id) },
    { label: 'Cerrar', action: () => panel.api.close(), disabled: api.panels.length === 1 },
  ]}
  getTabGroupChipContextMenuItems={() => ['rename', 'colorPicker', 'separator', 'close']}
/>
```

Items integrados: `'close' | 'closeOthers' | 'closeAll' | 'closeLeft' |
'closeRight' | 'maximize' | 'float' | 'popout' | 'pin' | 'separator'`.
Devuelve `[]` para suprimir el menú en casos concretos. Para items ricos usa
`{ component: MyItem, componentProps }` (React recibe `componentProps` directo)
o `{ element }` con un nodo DOM.

**Nota antd:** si prefieres un `Dropdown`/`ContextMenu` de antd en un
`rightHeaderActionsComponent`, hazlo, pero no dupliques el menú nativo: elige
uno de los dos caminos para cada zona.

## Watermark y grupos vacíos

```tsx
<DockviewReact
  watermarkComponent={() => (
    <Empty description="Arrastra un panel aquí o abre uno desde la paleta" />
  )}
  noPanelsOverlay="watermark"   // 'emptyGroup' mantiene un grupo vacío visible
  closeEmptyGroups={false}      // conserva grupos vacíos hasta cerrarlos explícitamente
/>
```

Con `closeEmptyGroups: false` puedes construir layouts fijos donde los paneles
entran y salen (dashboard de widgets) sin que la rejilla se desmorone.

## Modos de renderizado

| Modo | Comportamiento | Cuándo |
|---|---|---|
| `onlyWhenVisible` (default) | El DOM del panel oculto se elimina | Ahorro de memoria; contenido sin estado DOM propio |
| `always` | Se mantiene el DOM y se oculta con `visibility: hidden` | iframes, editores, scroll fino, reproductores |

`always` mantiene vivos timers, animaciones CSS, `requestAnimationFrame` y
vídeos en paneles ocultos. Páralos:

```tsx
useEffect(() => {
  const sub = api.onDidVisibilityChange(({ isVisible }) => {
    if (!isVisible) pauseWork(); else resumeWork();
  });
  return () => sub.dispose();
}, [api]);
```

Iframes: `always` es obligatorio, porque mover un iframe en el DOM lo recarga.

## Serialización y estado

```ts
const state = api.toJSON();          // SerializedDockview
api.fromJSON(state);                 // restaura paneles, grupos, floats, edges

const sub = api.onDidLayoutChange((event) => {
  // event.reasons: Set<'geometry' | 'structure' | 'activePanel' | 'panelTitle' | 'panelParameters'>
  persist(event.reasons);
});
```

`onDidLayoutChange` es un evento del `DockviewApi`, no una prop de
`DockviewReact`. Las props de React son `onReady`, `onDidDrop` y `onWillDrop`.

- `toJSON` **no** serializa el contenido ni los datos: solo ids, `component`,
  `params`, título, geometría, flotantes, edges y estado de pestañas.
- Los componentes deben estar registrados al restaurar; un `component`
  desconocido rompe la restauración. Valida el JSON antes de `fromJSON`.
- Persiste con debounce (300–500 ms) y por `reason`: `geometry` cambia en
  cada frame de arrastre.
- Puedes mover un grupo entre instancias: `serializeGroup(group)` +
  `addGroupFromJSON(data, options)`; y un panel con `addPanelFromJSON`.
- Historial: `undo()`, `redo()`, `canUndo`, `canRedo` (útil, aunque el
  "layout history" completo es Enterprise).

## Eventos

Paneles: `onDidAddPanel`, `onDidRemovePanel`, `onDidActivePanelChange`,
`onDidMovePanel`.
Grupos: `onDidAddGroup`, `onDidRemoveGroup`, `onDidActiveGroupChange`,
`onDidMaximizedGroupChange`, `onDidLocationChange` (grupo).
Layout: `onDidLayoutChange`, `onDidLayoutFromJSON`.
DnD: `onDidDrop`, `onWillDrop`, `onWillShowOverlay`.
Visibilidad: `onDidVisibilityChange` (panel).
Popout: `onDidAddPopoutGroup`, `onDidRemovePopoutGroup`,
`onWillClosePopoutWindow`, `onDidOpenPopoutWindowFail`.
Tab groups: `onDidCreateTabGroup`, `onDidTabGroupChange`.

Todos devuelven `{ dispose() }`: **guarda la suscripción y líbrala en el
cleanup** o acumularás handlers al remontar el workspace.

Patrón para sincronizar con un store:

```ts
useEffect(() => {
  const subs = [
    api.onDidActivePanelChange((p) => store.setActivePanel(p?.id ?? null)),
    api.onDidRemovePanel((p) => store.forgetPanel(p.id)),
  ];
  return () => subs.forEach((s) => s.dispose());
}, [api]);
```

## Temas

Objetos exportados (`themeDark`, `themeLight`, `themeAbyss`, `themeVisualStudio`,
`themeDracula`, `themeNord`, `themeCatppuccinMocha`, `themeMonokai`,
`themeGithubDark`, `themeGithubLight`, `themeSolarizedLight`, más variantes
`*Spaced`). Pasa `theme={themeAbyss}` al componente, o la clase
`dockview-theme-abyss` en `className` (necesario para splitview/paneview y para
temas extendidos por CSS).

Variables CSS personalizables (las que de verdad importan al integrar con antd):

```
--dv-group-view-background-color
--dv-tabs-and-actions-container-background-color
--dv-tabs-and-actions-container-height
--dv-tabs-and-actions-container-font-size
--dv-activegroup-visiblepanel-tab-background-color
--dv-activegroup-hiddenpanel-tab-background-color
--dv-inactivegroup-visiblepanel-tab-background-color
--dv-inactivegroup-hiddenpanel-tab-background-color
--dv-activegroup-visiblepanel-tab-color
--dv-activegroup-hiddenpanel-tab-color
--dv-inactivegroup-visiblepanel-tab-color
--dv-inactivegroup-hiddenpanel-tab-color
--dv-tab-divider-color
--dv-separator-border
--dv-active-sash-color
--dv-drag-over-background-color
--dv-drag-over-border-color
--dv-icon-hover-background-color
--dv-floating-box-shadow
--dv-background-color
--dv-paneview-header-border-color
--dv-tabs-container-scrollbar-color
```

Propiedades del objeto tema (no variables): `name`, `className`, `colorScheme`
(`'light' | 'dark'`, para scrollbars/controles nativos), `gap`,
`hideBorders`, `tabAnimation` (`'smooth' | 'default' | 'none'`),
`dndTabIndicator` (`'line' | 'fill'`), `dndOverlayMounting`,
`dndPanelOverlay`, `edgeGroupCollapsedSize`, `tabGroupIndicator`.

Extender un tema:

```css
.dockview-theme-abyss .dv-groupview.dv-active-group > .dv-tabs-and-actions-container {
  border-bottom: 2px solid var(--dv-activegroup-visiblepanel-tab-background-color);
}
```

El puente completo con antd está en `antd-tokens-y-tema.md`.

## Vue 3 y Angular

Vue 3:

```vue
<script setup lang="ts">
import 'dockview-vue/dist/styles/dockview.css';
import { DockviewVue, type DockviewReadyEvent } from 'dockview-vue';
function onReady(e: DockviewReadyEvent) {
  e.api.addPanel({ id: 'p1', component: 'my-panel', title: 'Panel 1' });
}
</script>
<template>
  <DockviewVue style="width:100%;height:100%" class="dockview-theme-abyss"
    :components="{ 'my-panel': MyPanel }" @ready="onReady" />
</template>
```

Angular: `DockviewAngularModule` + `<dv-dockview [components]="components"
class="dockview-theme-abyss" (ready)="onReady($event)">`. Los cambios de
referencia del registro de componentes fuerzan recreación; mantén el objeto
`components` estable (propiedad de clase, no getter que devuelva un objeto nuevo).

## Layouts anidados

`dockview-core` permite anidar: el contenido de un panel puede ser otro
`DockviewReact`. Solo si el requisito lo pide (p. ej. "cada documento tiene su
propia división"). Coste: dos estados que persistir y dos árboles de eventos.
Alternativa preferida: `Splitter` de antd dentro del panel, que no añade estado
serializable.

## Qué es de pago

El core es MIT. `dockview-enterprise` (licencia comercial, trial 30 días) añade
smart guides, DnD compass, undo/redo de layout completo, multi-row tabs,
pinned tabs, tab overflow con búsqueda, auto-hide edge groups y navegación
espacial por teclado. **Nunca asumas que están disponibles**: comprueba
`package.json` antes de usar esas props o el usuario verá un error de tipos.
