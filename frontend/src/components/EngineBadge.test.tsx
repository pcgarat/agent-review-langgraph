import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'

import { EngineBadge } from './EngineBadge'

describe('etiqueta de motor (036)', () => {
  it('con llm dice el motor y deja los modelos de cada rol en el title', () => {
    render(<EngineBadge choice={{ engine: 'llm', models: { correctness: 'a', arch: null } }} />)
    const badge = screen.getByTestId('engine-badge')
    expect(badge).toHaveTextContent('llm')
    expect(badge).toHaveAttribute('title', 'correctness: a · arch: sin modelo')
  })

  it('con claude dice el modelo del CLI', () => {
    render(<EngineBadge choice={{ engine: 'claude', models: { cli: 'glm5.3-flash' } }} />)
    expect(screen.getByTestId('engine-badge')).toHaveTextContent('claude · glm5.3-flash')
  })

  it('sin motor no pinta nada', () => {
    const { container } = render(<EngineBadge choice={{}} />)
    expect(container).toBeEmptyDOMElement()
  })
})
