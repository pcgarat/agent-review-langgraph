import { useCallback, useEffect, useState } from 'react'
import { Alert, Button, Flex, Skeleton, Tag, Tooltip, Typography } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'

import { api } from '@/api/client'
import { useWorkspace } from '@/config/workspace'
import { conclusionOf, configOf } from '@/help/evalTerms'
import { HelpTip } from '@/help/HelpTip'
import { openAnalyst, openEval, openGoldset } from '@/panels/desk/evalTabs'
import { runTabTitle, runTitle, runWhen, type RunSummary } from '@/panels/desk/runLabel'
import type { PanelParams } from '@/workspace/registry'

interface RunRow extends RunSummary {
  commit: string
}

/** Una medición de la lista (086 D5–D10): qué fue, cuándo y cómo acabó. */
function RunLine({ run, onOpen }: { run: RunRow; onOpen: () => void }) {
  const result = conclusionOf(run.conclusion)
  const config = run.config ? configOf(run.config) : null
  const when = runWhen(run.created_at)
  const cases = run.cases ?? []
  const detail = [run.id, cases.length > 0 ? cases.join(', ') : '', run.commit ? run.commit.slice(0, 7) : '']
    .filter((item) => item !== '')
    .join(' · ')
  return (
    <Button type="text" block onClick={onOpen} style={{ textAlign: 'left', height: 'auto', padding: '4px 8px' }}>
      <Flex vertical style={{ width: '100%', minWidth: 0 }}>
        <Flex justify="space-between" align="center" gap={8}>
          <Tooltip title={detail} mouseEnterDelay={0.3}>
            <Typography.Text
              strong
              style={{ minWidth: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
            >
              {runTitle(run)}
            </Typography.Text>
          </Tooltip>
          <HelpTip term={result.term} focusable={false}>
            <Tag color={result.color} style={{ marginInlineEnd: 0 }}>
              {result.label}
            </Tag>
          </HelpTip>
        </Flex>
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {when}
          {when && config ? ' · ' : ''}
          {config ? (
            <HelpTip term={config.term} focusable={false}>
              {config.label}
            </HelpTip>
          ) : null}
        </Typography.Text>
      </Flex>
    </Button>
  )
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
      setError(caught instanceof Error ? caught.message : 'No se pudieron leer las mediciones')
    }
  }, [example])

  useEffect(() => {
    void load()
  }, [load])

  if (example) {
    return (
      <div className="panel-scroll">
        <Typography.Text>El ejemplo no tiene mediciones.</Typography.Text>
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
            <HelpTip term="casos-de-prueba" focusable={false}>
              Casos de prueba
            </HelpTip>
          </Button>
          <Button size="small" onClick={() => openAnalyst(containerApi)}>
            <HelpTip term="analista" focusable={false}>
              Analista
            </HelpTip>
          </Button>
          <Button size="small" onClick={() => void load()}>
            Recargar
          </Button>
        </Flex>
        {error ? <Alert type="error" title={error} /> : null}
        {runs.length === 0 ? <Typography.Text>No hay mediciones.</Typography.Text> : null}
        {runs.map((run) => (
          <RunLine key={run.id} run={run} onOpen={() => openEval(containerApi, run.id, runTabTitle(run))} />
        ))}
      </Flex>
    </div>
  )
}
