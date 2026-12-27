import { useRef, useState } from 'react'
import { App, Button, Flex, Typography } from 'antd'

import { api, ApiError } from '@/api/client'
import { HelpTip } from '@/help/HelpTip'
import { failureText } from '@/panels/desk/goldset'

interface PushPreview {
  branch: string
  /** El commit que se enseña: el POST lo devuelve y se sube ese, o nada. */
  head: string
  remote: string
  upstream: string
  commits: { sha: string; subject: string }[]
  files: string[]
  ahead: number
  behind: number
  dirty: boolean
  set_upstream: boolean
  agent: boolean
  can_push: boolean
  reason: string
}

/** Sube la rama actual, con resumen y confirmación (089 D5). */
export function PushBranch() {
  const { modal, notification } = App.useApp()
  const [note, setNote] = useState<string | null>(null)
  const busy = useRef(false)

  async function ask() {
    if (busy.current) return
    busy.current = true
    try {
      const preview = await api.get<PushPreview>('/api/eval/push')
      const commits =
        preview.commits.length === 0
          ? 'No hay commits por delante.'
          : preview.commits.map((item) => `${item.sha} ${item.subject}`).join('\n')
      const files = preview.files.length === 0 ? 'Ningún fichero distinto.' : preview.files.join(', ')
      const extra = [
        preview.dirty ? 'Hay cambios sin commit: el push no los incluye.' : '',
        preview.set_upstream ? 'La rama aún no está en origin: se creará.' : '',
        preview.reason,
      ]
        .filter((item) => item !== '')
        .join(' ')
      modal.confirm({
        title: `Subir ${preview.branch} a ${preview.remote || 'origin'}`,
        content: (
          <Flex vertical gap={8}>
            <Typography.Text>Se suben todos los commits por delante del remoto, no solo la última grabación.</Typography.Text>
            <Typography.Paragraph style={{ whiteSpace: 'pre-wrap', margin: 0 }}>{commits}</Typography.Paragraph>
            <Typography.Text type="secondary">{files}</Typography.Text>
            {extra ? <Typography.Text type="secondary">{extra}</Typography.Text> : null}
          </Flex>
        ),
        okText: 'Subir',
        cancelText: 'Cancelar',
        okButtonProps: { disabled: !preview.can_push },
        onOk: async () => {
          if (!preview.can_push) return
          try {
            const done = await api.post<{ branch: string; pushed: number }>('/api/eval/push', {
              confirm: true,
              branch: preview.branch,
              head: preview.head,
            })
            setNote(`Se subió ${done.branch}: ${done.pushed} commit${done.pushed === 1 ? '' : 's'}.`)
          } catch (caught) {
            if (caught instanceof ApiError && caught.status === 504) {
              notification.warning({
                title: 'No se sabe si la rama se subió',
                description: `${failureText(caught, 'El servidor no contestó a tiempo')}. Míralo en el remoto antes de repetirlo.`,
                duration: 0,
              })
              return
            }
            notification.error({
              title: 'No se pudo subir',
              description: failureText(caught, 'No se pudo subir'),
              duration: 0,
            })
          }
        },
      })
    } catch (caught) {
      notification.error({
        title: 'No se pudo leer qué se subiría',
        description: failureText(caught, 'No se pudo leer qué se subiría'),
        duration: 0,
      })
    } finally {
      busy.current = false
    }
  }

  return (
    <Flex vertical gap={4}>
      <Flex gap={8} align="center" wrap>
        <Button onClick={() => void ask()}>
          <HelpTip term="subir-rama" focusable={false}>
            Subir la rama
          </HelpTip>
        </Button>
        <Typography.Text type="secondary">Enseña los commits que saldrían y pide confirmación. No fuerza el push.</Typography.Text>
      </Flex>
      {note !== null ? <Typography.Text type="secondary">{note}</Typography.Text> : null}
    </Flex>
  )
}
