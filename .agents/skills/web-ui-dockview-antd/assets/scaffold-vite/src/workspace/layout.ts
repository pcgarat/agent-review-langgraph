import type { AddPanelOptions, DockviewApi, SerializedDockview } from 'dockview-react';
import { KNOWN_COMPONENTS } from './panelRegistry';
import type { ConsoleParams, EditorParams, TableParams } from './types';

export const LAYOUT_SCHEMA_VERSION = 1;
export const LAYOUT_STORAGE_KEY = 'workspace.layout';

export interface StoredLayout {
  schemaVersion: number;
  updatedAt: string;
  dockview: SerializedDockview;
}

export const defaultPanels: (AddPanelOptions & { id: string })[] = [
  { id: 'outline:root', component: 'outline', title: 'Explorador' },
  {
    id: 'editor:readme',
    component: 'editor',
    title: 'README.md',
    params: { fileId: 'readme', label: 'README.md', language: 'markdown' } satisfies EditorParams,
    position: { direction: 'right', referencePanel: 'outline:root' },
  },
  {
    id: 'table:containers',
    component: 'table',
    title: 'Contenedores',
    params: { resource: 'containers' } satisfies TableParams,
    position: { direction: 'below', referencePanel: 'editor:readme' },
  },
  {
    id: 'console',
    component: 'console',
    title: 'Consola',
    params: {} satisfies ConsoleParams,
    position: { direction: 'below', referencePanel: 'table:containers' },
  },
];

/** Layout por defecto generado por código: la fuente de verdad, no un JSON pegado. */
export function applyDefaultLayout(api: DockviewApi): void {
  api.clear();
  for (const panel of defaultPanels) api.addPanel(panel);
  api.getPanel('editor:readme')?.api.setActive();
}

let saveTimer: ReturnType<typeof setTimeout> | undefined;

/** `onDidLayoutChange` dispara `geometry` en cada frame del arrastre. */
export function scheduleSaveLayout(api: DockviewApi, delayMs = 300): void {
  if (saveTimer !== undefined) window.clearTimeout(saveTimer);
  saveTimer = window.setTimeout(() => {
    saveTimer = undefined;
    saveLayout(api);
  }, delayMs);
}

export function saveLayout(api: DockviewApi): void {
  try {
    const stored: StoredLayout = {
      schemaVersion: LAYOUT_SCHEMA_VERSION,
      updatedAt: new Date().toISOString(),
      dockview: api.toJSON(),
    };
    localStorage.setItem(LAYOUT_STORAGE_KEY, JSON.stringify(stored));
  } catch (error) {
    console.warn('[workspace] no se pudo guardar el layout', error);
  }
}

export function restoreLayout(api: DockviewApi): void {
  const raw = localStorage.getItem(LAYOUT_STORAGE_KEY);
  if (!raw) {
    applyDefaultLayout(api);
    return;
  }

  try {
    const parsed = JSON.parse(raw) as Partial<StoredLayout>;
    if (parsed.schemaVersion !== LAYOUT_SCHEMA_VERSION || !parsed.dockview || !layoutUsesKnownPanels(parsed.dockview)) {
      applyDefaultLayout(api);
      return;
    }
    api.fromJSON(parsed.dockview);
  } catch (error) {
    console.warn('[workspace] layout corrupto, se restaura el de por defecto', error);
    applyDefaultLayout(api);
  }
}

function layoutUsesKnownPanels(state: SerializedDockview): boolean {
  return Object.values(state.panels).every(
    (panel) => panel.contentComponent !== undefined && KNOWN_COMPONENTS.has(panel.contentComponent),
  );
}
