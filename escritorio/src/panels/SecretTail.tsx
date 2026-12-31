import { Typography } from 'antd'

/** Un secreto guardado: asteriscos y su final. El resto no sale del servidor. */
export function SecretTail({ tail }: { tail: string | undefined }) {
  if (!tail) return null
  return <Typography.Text code>{`${'*'.repeat(12)}${tail}`}</Typography.Text>
}
