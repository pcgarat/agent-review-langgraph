import { useState } from 'react'
import { Alert, App, Button, Flex, Typography } from 'antd'
import { UndoOutlined } from '@ant-design/icons'

import { api } from '@/api/client'
import { PARAMETERS } from '@/config/catalog'
import { HelpTip } from '@/help/HelpTip'
import { sessionPath, useIsOperador, type AnalystSession } from '@/panels/desk/analyst'
import { failureText } from '@/panels/desk/goldset'

function labels(names: string[]): string {
  return names.map((name) => PARAMETERS[name]?.label ?? name).join(', ')
}

/** Lo que la sesión aplicó sin una persona, qué lo impidió y «Deshacer» (090 AN17). */
export function AppliedChanges({
  session,
  onChanged,
}: {
  session: AnalystSession
  onChanged: (session: AnalystSession) => void
}) {
  const { modal, notification } = App.useApp()
  const operador = useIsOperador()
  const [sending, setSending] = useState(false)
  const { applied } = session
  if (!applied) return null
  const { revision, changed, missing, undone } = applied

  async function undo() {
    setSending(true)
    try {
      onChanged(await api.post<AnalystSession>(`${sessionPath(session.id)}/undo`))
    } catch (caught) {
      notification.error({
        title: 'No se pudo deshacer',
        description: failureText(caught, 'No se pudo deshacer'),
        duration: 0,
      })
    } finally {
      setSending(false)
    }
  }

  function ask() {
    modal.confirm({
      title: 'Deshacer los ajustes de esta sesión',
      content: `Vuelven a su valor anterior y se publican al momento: ${labels(changed)}. Lo que se haya publicado después en otros ajustes se conserva.`,
      okText: 'Volver al valor anterior',
      cancelText: 'No, dejarlos',
      onOk: () => undo(),
    })
  }

  return (
    <Flex vertical gap={8}>
      <Typography.Text strong>
        <HelpTip term="lo-aplicado-solo">Lo que se ha aplicado solo</HelpTip>
      </Typography.Text>
      {revision > 0 ? (
        undone !== undefined ? (
          <Alert
            type="info"
            showIcon
            title="Ajustes deshechos"
            description={`Los deshizo ${undone.actor} en la revisión ${undone.revision}: ${labels(changed)}.`}
          />
        ) : (
          <Alert
            type="success"
            showIcon
            title={`Ajustes publicados en la revisión ${revision}`}
            description={
              <>
                {labels(changed)}. Valen desde la siguiente revisión.
                {!operador ? ' Solo el rol operador puede deshacerlos.' : ''}
              </>
            }
            action={
              <Button size="small" icon={<UndoOutlined />} disabled={!operador} loading={sending} onClick={ask}>
                Deshacer
              </Button>
            }
          />
        )
      ) : null}
      {missing.length > 0 ? (
        <Alert
          type="info"
          showIcon
          title={revision > 0 ? 'El PR lo acepta una persona' : 'No se ha aplicado nada solo'}
          description={
            <>
              Lo que ha faltado:
              <ul style={{ margin: '4px 0 0', paddingInlineStart: 20 }}>
                {missing.map((reason) => (
                  <li key={reason}>{reason}</li>
                ))}
              </ul>
            </>
          }
        />
      ) : null}
    </Flex>
  )
}
