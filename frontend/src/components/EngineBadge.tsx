import type { ReviewChoice } from '@/api/types/state'

import { engineLabel, modelsSummary } from './engine'

/** Motor (y modelo del CLI) de una fila; los modelos de cada rol, al pasar el ratón. */
export function EngineBadge({ choice }: { choice: ReviewChoice }) {
  const label = engineLabel(choice)
  if (label === '') return null
  const models = modelsSummary(choice)
  return (
    <span
      className="engine-badge d-block small text-body-secondary"
      title={models === '' ? undefined : models}
      data-testid="engine-badge"
    >
      {label}
    </span>
  )
}
