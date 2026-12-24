import { useCallback, useEffect, useState } from 'react'
import { Alert, Button, Flex, Skeleton, Typography } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'

import { api } from '@/api/client'
import { useWorkspace } from '@/config/workspace'
import { conclusionTerm, runModeTerm } from '@/help/evalTerms'
import { HelpTip } from '@/help/HelpTip'
import { openEval, openGoldset } from '@/panels/desk/evalTabs'
import type { PanelParams } from '@/workspace/registry'

interface RunRow {
  id: string
  created_at: string | null
  mode: string
  command: string
  conclusion: string
  commit: string
}

function useExample(): boolean {
  try {
    return useWorkspace().mode === 'example'
  } catch {
    return false
  }
}

export function EvalNav({ containerApi }: IDockviewPanelProps<PanelParams>) {
  const example = useExample()
  const [runs, setRuns] = useState<RunRow[] | null>(example ? [] : null)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(async () => {
    if (example) return
    try {
      const body = await api.get<{ runs?: RunRow[] }>('/api/eval-runs')
      setRuns(Array.isArray(body.runs) ? body.runs : [])
      setError(null)
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'No se pudieron leer las corridas')
    }
  }, [example])

  useEffect(() => {
    void load()
  }, [load])

  if (example) {
    return (
      <div className="panel-scroll">
        <Typography.Text>El ejemplo no tiene corridas.</Typography.Text>
      </div>
    )
  }
  if (runs === null) {
    return (
      <div className="panel-scroll">
        <Skeleton active paragraph={{ rows: 4 }} />
      </div>
    )
  }
  return (
    <div className="panel-scroll">
      <Flex vertical gap={8}>
        <Flex gap={8}>
          <Button type="primary" size="small" onClick={() => openGoldset(containerApi)}>
            <HelpTip term="gold-set" focusable={false}>
              Gold set
            </HelpTip>
          </Button>
          <Button size="small" onClick={() => void load()}>
            Recargar
          </Button>
        </Flex>
        {error ? <Alert type="error" title={error} /> : null}
        {runs.length === 0 ? <Typography.Text>No hay corridas.</Typography.Text> : null}
        {runs.map((run) => (
          <Button key={run.id} type="text" onClick={() => openEval(containerApi, run.id)} style={{ textAlign: 'left', height: 'auto' }}>
            <span>
              <HelpTip term={run.conclusion ? conclusionTerm(run.conclusion) : 'corrida'} focusable={false}>
                {run.conclusion || run.command}
              </HelpTip>
              {' · '}
              <HelpTip term={runModeTerm(run.mode)} focusable={false}>
                {run.mode}
              </HelpTip>
              {run.commit ? (
                <>
                  {' · '}
                  <HelpTip term="commit-de-la-corrida" focusable={false}>
                    {run.commit.slice(0, 7)}
                  </HelpTip>
                </>
              ) : null}
            </span>
          </Button>
        ))}
      </Flex>
    </div>
  )
}
