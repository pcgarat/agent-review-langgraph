import { Input } from 'antd'

interface YamlFieldProps {
  id: string
  /** Texto YAML tal cual se publica. */
  value: string
  disabled: boolean
  helpId: string
  /** Mensaje del `400` del servidor, si lo hubo al publicar. */
  error: string | null
  onChange: (value: string) => void
  onBlur: () => void
}

/**
 * Línea que señala un `400` del servidor, que la escribe como «… (línea 7)».
 *
 * El servidor valida el documento con el mismo cargador que lee el fichero
 * (`panel_config._coerce_document`), así que aquí no se duplica la validación:
 * solo se lee el número para señalarlo.
 */
export function yamlErrorLine(message: string | null): number | null {
  if (message === null) return null
  const match = /\(línea (\d+)\)/.exec(message)
  return match === null ? null : Number(match[1])
}

/**
 * Editor de un dial documento (040 D7, IM16).
 *
 * Publica el YAML tal como se escribe: el servidor lo valida y responde `400`
 * con la línea. La franja marca esa línea para no obligar a contarla a ojo.
 */
export function YamlField({
  id,
  value,
  disabled,
  helpId,
  error,
  onChange,
  onBlur,
}: YamlFieldProps) {
  const line = yamlErrorLine(error)

  return (
    <div className="yaml-field" data-error-line={line ?? undefined}>
      <Input.TextArea
        id={id}
        value={value}
        disabled={disabled}
        autoSize={{ minRows: 4, maxRows: 22 }}
        style={{ fontFamily: 'monospace' }}
        aria-describedby={helpId}
        aria-invalid={error !== null}
        onChange={(event) => onChange(event.target.value)}
        onBlur={onBlur}
        placeholder={'default_action: report\nrules: []'}
      />
      {line !== null ? (
        <p className="yaml-field__line" data-testid={`${id}-line`}>
          Línea {line}
        </p>
      ) : null}
    </div>
  )
}
