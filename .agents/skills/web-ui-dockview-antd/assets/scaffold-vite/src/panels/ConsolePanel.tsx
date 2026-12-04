import { useEffect, useRef, useState } from 'react';
import { Empty, Flex, Tag, Typography } from 'antd';
import type { IDockviewPanelProps } from 'dockview-react';
import type { ConsoleParams } from '../workspace/types';

interface Line {
  id: number;
  level: 'info' | 'warn' | 'error';
  text: string;
}

const SEED: Line[] = [
  { id: 1, level: 'info', text: 'workspace listo' },
  { id: 2, level: 'info', text: 'paneles restaurados desde el layout guardado' },
  { id: 3, level: 'warn', text: 'este panel es singleton: abrirlo de nuevo solo lo activa' },
];

const COLOR: Record<Line['level'], string> = {
  info: 'default',
  warn: 'orange',
  error: 'red',
};

export function ConsolePanel({ api }: IDockviewPanelProps<ConsoleParams>) {
  const [lines, setLines] = useState<Line[]>(SEED);
  const nextId = useRef(SEED.length + 1);

  const visible = useRef(true);

  useEffect(() => {
    const sub = api.onDidVisibilityChange(({ isVisible }) => {
      visible.current = isVisible;
    });
    return () => sub.dispose();
  }, [api]);

  // `renderer: 'always'` deja este efecto vivo con el panel oculto: no hagas
  // trabajo si la pestaña no se está viendo.
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (!visible.current) return;
      const id = nextId.current++;
      setLines((prev) => [...prev.slice(-100), { id, level: 'info', text: `tick ${id}` }]);
    }, 4000);
    return () => window.clearInterval(timer);
  }, []);

  return (
    <Flex vertical style={{ height: '100%', minHeight: 0 }}>
      <Flex gap="small" align="center" style={{ padding: 12, borderBottom: '1px solid var(--ant-color-border-secondary)' }}>
        <Typography.Text strong>Consola</Typography.Text>
        <Tag>{lines.length} líneas</Tag>
      </Flex>
      <div style={{ flex: 1, minHeight: 0, overflow: 'auto', padding: 12, fontFamily: 'var(--ant-font-family-code)' }}>
        {lines.length === 0 ? (
          <Empty description="Sin salida" />
        ) : (
          lines.map((line) => (
            <Flex key={line.id} gap="small" style={{ fontSize: 12, lineHeight: '20px' }}>
              <Tag color={COLOR[line.level]} style={{ marginInlineEnd: 0 }}>
                {line.level}
              </Tag>
              <span>{line.text}</span>
            </Flex>
          ))
        )}
      </div>
    </Flex>
  );
}
