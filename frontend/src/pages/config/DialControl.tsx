import { useRef, useState } from 'react'
import { CButton, CFormInput, CFormSelect, CFormSwitch, CFormTextarea } from '@coreui/react'

import { dialKind, dialSpec, type DialKind } from './catalog'
import { isPristine, type DraftValue } from './draft'
import type { DialChoice } from './engines'

interface DialControlProps {
  name: string
  initial: unknown
  value: DraftValue | undefined
  disabled: boolean
  /** Opciones calculadas fuera (anuncio del worker, 036); mandan sobre el catálogo. */
  choices?: readonly DialChoice[]
  /** Mensaje del `400` del servidor para este dial, si lo hubo (040 IM16). */
  error?: string | null
  onChange: (value: DraftValue) => void
}

/**
 * Un dial con su control, su ayuda y su Restaurar (029, C1/C2).
 *
 * El control sale del tipo del **valor inicial**, no del nombre: es la regla de
 * `_dial_control` en `ui.py`. Un `Literal` no se distingue de un texto por su
 * valor, así que su lista de opciones viene del catálogo.
 */
export function DialControl({
  name,
  initial,
  value,
  disabled,
  choices,
  error = null,
  onChange,
}: DialControlProps) {
  const kind = dialKind(name, initial)
  const spec = dialSpec(name)
  const bounds = spec?.bounds
  const canDisable = spec?.canDisable === true && kind === 'number'
  // Mientras se escribe, un «0» no apaga el tope: desmontaría el campo con el
  // foco dentro. Al salir del campo, 0 sí significa apagado.
  const [editing, setEditing] = useState(false)
  const off = canDisable && value === '0' && !editing
  const remembered = useRef(positiveSeed(off ? initial : value))
  const pristine = isPristine(kind, value, initial)
  const controlId = `dial-${name}`
  const helpId = `dial-${name}-help`

  const stateClass = !pristine ? 'config-dial config-dial--modified' : 'config-dial'

  return (
    <div className={stateClass} data-testid={`dial-${name}`}>
      <div className="config-dial-head">
        <label className="config-dial-name" htmlFor={controlId}>
          {name}
        </label>
        <code className="config-dial-value num small text-body-secondary">
          inicial {formatInitial(initial)}
        </code>
        <CButton
          type="button"
          size="sm"
          color="secondary"
          variant="ghost"
          className="ms-auto"
          // Restaurar sin cambio no hace nada: un botón activo ahí es ruido.
          disabled={pristine || disabled}
          onClick={() => onChange(restored(kind, initial))}
        >
          Restaurar
        </CButton>
      </div>

      <div className="config-dial-control">
        {kind === 'document' ? (
          <CFormTextarea
            id={controlId}
            rows={8}
            disabled={disabled}
            className="font-monospace small"
            value={typeof value === 'string' ? value : documentText(value)}
            aria-describedby={helpId}
            aria-invalid={error !== null}
            onChange={(event) => onChange(event.target.value)}
          />
        ) : kind === 'bool' ? (
          <CFormSwitch
            id={controlId}
            checked={value === true}
            disabled={disabled}
            aria-describedby={helpId}
            onChange={(event) => onChange(event.target.checked)}
          />
        ) : kind === 'enum' ? (
          <CFormSelect
            id={controlId}
            value={typeof value === 'string' ? value : ''}
            disabled={disabled}
            aria-describedby={helpId}
            options={enumOptions(
              choices ?? (spec?.options ?? []).map((option) => ({ value: option, label: option })),
              initial,
              value,
            )}
            onChange={(event) => onChange(event.target.value)}
          />
        ) : (
          <div className="d-flex flex-column gap-2">
            {canDisable ? (
              <CFormSwitch
                id={`${controlId}-enabled`}
                label="Limitar turnos"
                checked={!off}
                disabled={disabled}
                aria-describedby={helpId}
                onChange={(event) => {
                  if (event.target.checked) {
                    onChange(remembered.current)
                    return
                  }
                  const current = Number(value)
                  if (Number.isFinite(current) && current >= 1) {
                    remembered.current = String(current)
                  }
                  onChange('0')
                }}
              />
            ) : null}
            {off ? null : (
              <CFormInput
                id={controlId}
                type={kind === 'number' ? 'number' : 'text'}
                inputMode={kind === 'number' ? 'decimal' : undefined}
                min={canDisable ? 1 : bounds?.min}
                max={bounds?.max}
                step={bounds?.step}
                autoComplete="off"
                value={typeof value === 'string' ? value : ''}
                disabled={disabled}
                aria-describedby={helpId}
                onFocus={() => setEditing(true)}
                onBlur={() => setEditing(false)}
                onChange={(event) => onChange(event.target.value)}
              />
            )}
          </div>
        )}
      </div>

      <p id={helpId} className="config-dial-help small text-body-secondary mb-0">
        {spec?.help ?? 'Sin ayuda: esta versión del panel no conoce este dial.'}
      </p>
      {error !== null ? (
        <p className="config-dial-error small text-danger mb-0" role="alert" data-testid={`dial-${name}-error`}>
          {error}
        </p>
      ) : null}
    </div>
  )
}

/** El inicial tal como se lee en el paso de la página HTML: sin comillas raras. */
function positiveSeed(initial: unknown): string {
  const parsed = Number(initial)
  return Number.isFinite(parsed) && parsed >= 1 ? String(parsed) : '200'
}

/** Un documento llega como objeto; el editor trabaja con texto. */
function documentText(value: unknown): string {
  if (typeof value === 'string') return value
  if (value === null || value === undefined) return ''
  return JSON.stringify(value, null, 2)
}

function formatInitial(initial: unknown): string {
  if (typeof initial === 'boolean') return initial ? 'sí' : 'no'
  if (initial !== null && typeof initial === 'object') return '(documento)'
  if (initial === '') return '(vacío)'
  return String(initial ?? '—')
}

/**
 * Opciones del select, con el inicial y el valor actual delante si faltan.
 *
 * `CFormSelect` ignora `children` cuando recibe `options`, así que la lista se
 * compone aquí. El entorno puede haber arrancado con un valor fuera del `Literal`
 * (más viejo o más nuevo que este panel), o lo publicado puede ser un modelo que
 * el worker ya no anuncia: sin su opción, el select enseñaría la primera y
 * parecería un cambio que nadie hizo.
 */
function enumOptions(
  allowed: readonly DialChoice[],
  initial: unknown,
  value: DraftValue | undefined,
): DialChoice[] {
  const known = new Set(allowed.map((option) => option.value))
  const painted = String(initial ?? '')
  const extra: DialChoice[] = []
  if (!known.has(painted)) {
    extra.push({ value: painted, label: `${painted || '(vacío)'} (inicial)` })
    known.add(painted)
  }
  if (typeof value === 'string' && !known.has(value)) {
    extra.push({ value, label: `${value} (publicado)` })
  }
  return [...extra, ...allowed]
}

function restored(kind: DialKind, initial: unknown): DraftValue {
  if (kind === 'bool') return initial === true
  if (kind === 'document') return JSON.stringify(initial ?? {}, null, 2)
  return String(initial ?? '')
}
