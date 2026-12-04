// Type alias, no interface: Dockview exige un index signature en `params` y
// una interface no lo tiene de forma implícita. Un `type` sí.
export type EditorParams = {
  fileId: string;
  label: string;
  language?: string;
};

export type TableParams = {
  resource: 'containers' | 'images';
};

export type ConsoleParams = Record<string, never>;
export type OutlineParams = Record<string, never>;
