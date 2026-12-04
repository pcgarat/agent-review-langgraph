import type { FC } from 'react';
import type { IDockviewPanelProps } from 'dockview-react';
import { EditorPanel } from '../panels/EditorPanel';
import { TablePanel } from '../panels/TablePanel';
import { ConsolePanel } from '../panels/ConsolePanel';
import { OutlinePanel } from '../panels/OutlinePanel';
import type { ConsoleParams, EditorParams, TableParams } from './types';

/**
 * Registro único: es el contrato entre lo que el layout serializa (`component`)
 * y el componente React que lo pinta. Añadir un panel = añadir una entrada aquí.
 */
export const panelComponents = {
  editor: EditorPanel as FC<IDockviewPanelProps<EditorParams>>,
  table: TablePanel as FC<IDockviewPanelProps<TableParams>>,
  console: ConsolePanel as FC<IDockviewPanelProps<ConsoleParams>>,
  outline: OutlinePanel,
} satisfies Record<string, FC<IDockviewPanelProps>>;

export const KNOWN_COMPONENTS: ReadonlySet<string> = new Set(Object.keys(panelComponents));
