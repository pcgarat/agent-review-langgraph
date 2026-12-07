import { render, screen } from '@testing-library/react'
import { ConfigProvider } from 'antd'

import { Photo, photoOf, type LaunchSnapshot } from '@/panels/desk/Photo'

const factory: Record<string, unknown> = {
  review_engine: 'llm',
  llm_max_findings: 10,
  llm_budget_tokens_per_pr: 2_000_000,
  llm_batch_max_chars: 20_000,
  claude_max_turns: 0,
  twg_bin: 'twg',
  github_repo: 'app',
}

const launch: LaunchSnapshot = {
  revision: 1,
  at: '2026-12-04T09:00:00+00:00',
  actor: 'ana',
  overrides: {
    review_engine: 'llm',
    llm_max_findings: 10,
    llm_budget_tokens_per_pr: 2_000_000,
    llm_batch_max_chars: 100,
    claude_max_turns: 0,
    twg_bin: 'twg',
    github_repo: 'app',
  },
}

/** El segundo tramo trae otro documento. La foto no lo lee. */
const segments = [
  { revision: 1, at: '2026-12-04T09:00:00+00:00' },
  {
    revision: 2,
    at: '2026-12-05T10:00:00+00:00',
    overrides: {
      review_engine: 'claude',
      llm_max_findings: 9,
      marker: 'tramo-dos',
    },
  },
]

describe('foto del arranque', () => {
  it('usa solo el documento de launch y cierra los diales de fábrica', () => {
    const model = photoOf({ launch, factory, dial_segments: segments, provider: 'twg' })
    expect(model.kind).toBe('snapshot')
    if (model.kind !== 'snapshot') return

    expect(model.revision).toBe(1)
    const texts = model.sections.flatMap((section) =>
      [...section.open, ...section.closed].map((dial) => dial.text),
    )
    expect(texts).not.toContain('9')
    expect(texts).not.toContain('tramo-dos')
    expect(JSON.stringify(model)).not.toContain('claude')

    const lotes = model.sections.find((section) => section.id === 'lotes')
    expect(lotes?.closed.map((dial) => dial.name).sort()).toEqual([
      'llm_budget_tokens_per_pr',
      'llm_max_findings',
    ])
    expect(lotes?.open).toEqual([expect.objectContaining({ name: 'llm_batch_max_chars', text: '100' })])

    const repo = model.sections.find((section) => section.id === 'repositorio')
    expect(repo?.closed.map((dial) => dial.name)).toEqual(['twg_bin'])
    expect(model.sections.some((section) => section.closed.some((dial) => dial.name === 'github_repo'))).toBe(
      false,
    )
    expect(model.sections.some((section) => section.id === 'claude')).toBe(false)

    const both = photoOf({ launch, factory, dial_segments: segments, provider: null })
    if (both.kind !== 'snapshot') throw new Error('sin proveedor también hay foto')
    const repoBoth = both.sections.find((section) => section.id === 'repositorio')
    expect(repoBoth?.closed.map((dial) => dial.name).sort()).toEqual(['github_repo', 'twg_bin'])
  })

  it('pinta cerrados los que coinciden con fábrica, con su número', () => {
    render(
      <ConfigProvider>
        <Photo launch={launch} factory={factory} dial_segments={segments} provider="twg" />
      </ConfigProvider>,
    )
    expect(screen.getByRole('button', { name: /2 de fábrica/ })).toHaveAttribute('aria-expanded', 'false')
    expect(screen.getByText('Tamaño de cada lote')).toBeInTheDocument()
    expect(screen.getByText('100')).toBeInTheDocument()
    expect(screen.queryByText('tramo-dos')).not.toBeInTheDocument()
    expect(screen.queryByText('9')).not.toBeInTheDocument()
  })

  it('sin launch y sin tramos dice que saldrá con lo publicado ahora', () => {
    expect(photoOf({ launch: null, factory }).kind).toBe('pending')
    render(
      <ConfigProvider>
        <Photo launch={null} factory={factory} />
      </ConfigProvider>,
    )
    expect(screen.getByText('Saldrá con lo publicado ahora.')).toBeInTheDocument()
  })

  it('sin launch y con tramos no presenta lo publicado como arranque', () => {
    expect(photoOf({ launch: null, factory, dial_segments: segments }).kind).toBe('missing')
    render(
      <ConfigProvider>
        <Photo launch={null} factory={factory} dial_segments={segments} traced />
      </ConfigProvider>,
    )
    expect(screen.getByText('No hay foto del arranque.')).toBeInTheDocument()
    expect(screen.queryByText('Saldrá con lo publicado ahora.')).not.toBeInTheDocument()
    expect(screen.queryByText('tramo-dos')).not.toBeInTheDocument()
  })
})
