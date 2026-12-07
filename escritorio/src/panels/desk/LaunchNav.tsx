import { useLayoutEffect } from 'react'
import { Typography } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'

import { useWorkspace } from '@/config/workspace'
import type { PanelParams } from '@/workspace/registry'

export function LaunchNav({ api, containerApi }: IDockviewPanelProps<PanelParams>) {
  const engine = publishedEngine(useWorkspace().document?.initial.review_engine)

  useLayoutEffect(() => {
    // Al restaurar, la ficha de la derecha sigue donde estaba: solo al abrir esta pestaña.
    let visible = api.isVisible
    const sub = api.onDidVisibilityChange((event) => {
      const becameVisible = event.isVisible && !visible
      visible = event.isVisible
      if (becameVisible) containerApi.getPanel('launch')?.api.setActive()
    })
    return () => sub.dispose()
  }, [api, containerApi])

  return (
    <div className="panel-scroll">
      <Typography.Title level={5} style={{ marginTop: 0 }}>
        Lanzar
      </Typography.Title>
      <Typography.Text>{engine}</Typography.Text>
    </div>
  )
}

function publishedEngine(value: unknown): string {
  if (value === 'claude') return 'Motor publicado: Claude (skill)'
  if (value === 'llm') return 'Motor publicado: Revisores del grafo'
  return 'Aún no hay motor publicado.'
}
