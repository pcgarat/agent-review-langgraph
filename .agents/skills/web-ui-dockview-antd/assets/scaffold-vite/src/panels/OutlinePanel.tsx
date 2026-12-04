import { useState } from 'react';
import { Flex, Segmented, Tree, Typography } from 'antd';
import type { DataNode } from 'antd/es/tree';
import type { IDockviewPanelProps } from 'dockview-react';
import type { OutlineParams } from '../workspace/types';

const TREE: DataNode[] = [
  {
    title: 'src',
    key: 'src',
    children: [
      { title: 'layout', key: 'src/layout', children: [{ title: 'WorkspaceShell.tsx', key: 'src/layout/WorkspaceShell.tsx', isLeaf: true }] },
      { title: 'panels', key: 'src/panels', children: [
        { title: 'EditorPanel.tsx', key: 'src/panels/EditorPanel.tsx', isLeaf: true },
        { title: 'TablePanel.tsx', key: 'src/panels/TablePanel.tsx', isLeaf: true },
        { title: 'ConsolePanel.tsx', key: 'src/panels/ConsolePanel.tsx', isLeaf: true },
      ] },
      { title: 'workspace', key: 'src/workspace' },
    ],
  },
];

export function OutlinePanel(_props: IDockviewPanelProps<OutlineParams>) {
  const [mode, setMode] = useState<'Archivos' | 'Símbolos'>('Archivos');

  return (
    <Flex vertical gap="small" style={{ height: '100%', minHeight: 0, padding: 12 }}>
      <Segmented
        size="small"
        value={mode}
        onChange={(value) => setMode(value as typeof mode)}
        options={['Archivos', 'Símbolos']}
      />
      {mode === 'Archivos' ? (
        <Tree.DirectoryTree defaultExpandAll treeData={TREE} />
      ) : (
        <Typography.Text type="secondary">Sin símbolos en el fichero activo.</Typography.Text>
      )}
    </Flex>
  );
}
