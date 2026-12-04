import type {
  AddPanelOptions,
  DockviewApi,
  IDockviewPanel,
} from 'dockview-react';

/**
 * Abre el panel o activa el existente. Los ids deben ser deterministas: un id
 * aleatorio por render duplica pestañas y rompe la restauración del layout.
 * Sin `position`, Dockview añade el panel al grupo activo (comportamiento 'within').
 */
export function openOrActivate(
  api: DockviewApi,
  options: AddPanelOptions & { id: string },
): IDockviewPanel {
  const existing = api.getPanel(options.id);
  if (existing) {
    if (!existing.api.isActive) existing.api.setActive();
    return existing;
  }
  return api.addPanel(options);
}

export function closePanel(api: DockviewApi, panelId: string): void {
  api.getPanel(panelId)?.api.close();
}
