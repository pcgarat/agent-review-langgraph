import { useEffect, useState } from 'react';
import { CloseOutlined, FileTextOutlined, TableOutlined, CodeOutlined, FolderOutlined } from '@ant-design/icons';
import type { IDockviewPanelHeaderProps } from 'dockview-react';

const ICONS: Record<string, React.ReactNode> = {
  editor: <FileTextOutlined />,
  table: <TableOutlined />,
  console: <CodeOutlined />,
  outline: <FolderOutlined />,
};

/**
 * Tab propio: icono por tipo de panel y título vivo.
 * DockviewDefaultTab no permite sustituir su contenido (el título se pinta
 * internamente), así que replicamos su estructura mínima y conservamos las
 * clases `dv-default-tab*`, de las que dependen los estilos del tema.
 */
export function WorkspaceTab({ api }: IDockviewPanelHeaderProps) {
  const [title, setTitle] = useState(api.title);
  const [isActive, setIsActive] = useState(api.isActive);

  useEffect(() => {
    const subs = [
      api.onDidTitleChange((event) => setTitle(event.title)),
      api.onDidActiveChange((event) => setIsActive(event.isActive)),
    ];
    return () => subs.forEach((sub) => sub.dispose());
  }, [api]);

  return (
    <div className="dv-default-tab" data-active={isActive}>
      <span className="dv-default-tab-content tab-title">
        <span aria-hidden>{ICONS[String(api.component)] ?? <FileTextOutlined />}</span>
        {title ?? api.id}
      </span>
      <button
        type="button"
        className="dv-default-tab-action"
        aria-label={`Cerrar ${title ?? api.id}`}
        onPointerDown={(event) => event.preventDefault()}
        onClick={(event) => {
          event.preventDefault();
          api.close();
        }}
      >
        <CloseOutlined />
      </button>
    </div>
  );
}

export const tabComponents = { workspaceTab: WorkspaceTab };
