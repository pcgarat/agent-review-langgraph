import { beforeEach, describe, expect, it, vi } from 'vitest'
class ResizeObserverStub {
  observe() {}
  unobserve() {}
  disconnect() {}
}
globalThis.ResizeObserver ??= ResizeObserverStub as unknown as typeof ResizeObserver

vi.stubGlobal('matchMedia', (query: string) => ({
  matches: false,
  media: query,
  onchange: null,
  addListener: () => undefined,
  removeListener: () => undefined,
  addEventListener: () => undefined,
  removeEventListener: () => undefined,
  dispatchEvent: () => false,
}))

import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { App, Button, ConfigProvider } from 'antd'
import type { IDockviewPanelProps } from 'dockview-react'

import { ApiError } from '@/api/client'
import { helpTargetFor } from '@/help/context'
import { HelpProvider } from '@/help/HelpContext'
import { resetHelpCache, type HelpIndex } from '@/help/helpApi'
import HelpMarkdown from '@/help/HelpMarkdown'
import { glossaryIndex, HelpPanel, menuLabel, pageOutline } from '@/help/HelpPanel'
import { HelpTip } from '@/help/HelpTip'
import { headingAnchor, resolveLink, slugify } from '@/help/links'
import type { PanelParams } from '@/workspace/registry'

const harness = vi.hoisted(() => ({ get: vi.fn() }))

vi.mock('@/api/client', async () => {
  const actual = await vi.importActual<typeof import('@/api/client')>('@/api/client')
  return { ...actual, api: { get: (...args: unknown[]) => harness.get(...args), post: vi.fn(), del: vi.fn() } }
})

const INDEX: HelpIndex = {
  sections: [
    {
      id: 'inicio',
      title: 'Ayuda',
      pages: [{ slug: 'index', title: 'Ayuda', kind: 'indice', order: 0, summary: '', panel: '' }],
    },
    {
      id: 'evaluaciones',
      title: 'Evaluaciones',
      pages: [
        { slug: 'index', title: 'Evaluaciones', kind: 'indice', order: 0, summary: '', panel: '' },
        { slug: 'glosario', title: 'Glosario', kind: 'glosario', order: 5, summary: '', panel: '' },
        { slug: 'pantalla-corridas', title: 'Pantalla: corridas', kind: 'pantalla', order: 10, summary: '', panel: 'evalNav' },
        { slug: 'pantalla-corrida', title: 'Pantalla: corrida', kind: 'pantalla', order: 20, summary: 'La ficha.', panel: 'eval' },
      ],
    },
  ],
}

const PAGES: Record<string, string> = {
  'inicio/index': 'Bienvenida a la ayuda.',
  'evaluaciones/index': 'La sección.',
  'evaluaciones/pantalla-corridas': 'La lista.',
  'evaluaciones/pantalla-corrida': [
    'Entrada.',
    '',
    '## Qué ves',
    '',
    'Mira el [recall](glosario#recall) y vuelve al [inicio](../inicio/index).',
    '',
    '## Paso 1. Abre la corrida',
    '',
    'Texto.',
    '',
    '## ¿Y después?',
    '',
    '> [!TECH]',
    '> Lo calcula `eval_runs`.',
  ].join('\n'),
  'evaluaciones/glosario': [
    'Entrada.',
    '',
    '## Métricas',
    '',
    '### Recall {#recall}',
    '',
    'Parte de lo esperado que salió.',
    '',
    '### Cobertura {#cobertura}',
    '',
    'Ficheros vistos.',
  ].join('\n'),
}

function serve(path: string): Promise<unknown> {
  if (path === '/api/help') return Promise.resolve(INDEX)
  if (path === '/api/help/evaluaciones/terminos')
    return Promise.resolve({ terms: { recall: { title: 'Recall', short: 'Parte de lo `esperado` que salió.' } } })
  const match = /^\/api\/help\/([a-z-]+)\/([a-z-]+)$/.exec(path)
  const key = match ? `${match[1]}/${match[2]}` : ''
  const markdown = PAGES[key]
  if (match === null || markdown === undefined) return Promise.reject(new ApiError(404, 'no'))
  const page = INDEX.sections.find((item) => item.id === match[1])?.pages.find((item) => item.slug === match[2])
  return Promise.resolve({ section: match[1], ...page, markdown })
}

function panelProps(params: PanelParams): IDockviewPanelProps<PanelParams> {
  return { params } as unknown as IDockviewPanelProps<PanelParams>
}

function renderPanel(target: { section: string; slug: string; anchor?: string; notice?: string }) {
  const params: PanelParams = { panel: 'help', target, nonce: 1 }
  return render(
    <ConfigProvider>
      <App>
        <HelpPanel {...panelProps(params)} />
      </App>
    </ConfigProvider>,
  )
}

beforeEach(() => {
  resetHelpCache()
  harness.get.mockReset()
  harness.get.mockImplementation(serve)
  Element.prototype.scrollIntoView = vi.fn()
})

describe('enlaces y anclas', () => {
  it('saca el ancla del texto sin tildes ni signos', () => {
    expect(slugify('Paso 1. Abre la corrida')).toBe('paso-1-abre-la-corrida')
    expect(slugify('¿Qué ves?')).toBe('que-ves')
    expect(slugify('Qué hacer si…')).toBe('que-hacer-si')
    expect(slugify('El `año` de la [huella](glosario#huella)')).toBe('el-ano-de-la-huella')
    expect(headingAnchor('Recall {#recall}')).toBe('recall')
  })

  it('resuelve enlaces de la misma sección, de otra y de la misma página', () => {
    expect(resolveLink('glosario#recall', 'evaluaciones')).toEqual({ section: 'evaluaciones', slug: 'glosario', anchor: 'recall' })
    expect(resolveLink('../inicio/index', 'evaluaciones')).toEqual({ section: 'inicio', slug: 'index' })
    expect(resolveLink('#que-ves', 'evaluaciones')).toEqual({ section: 'evaluaciones', slug: '', anchor: 'que-ves' })
    expect(resolveLink('https://example.com', 'evaluaciones')).toBeNull()
    expect(resolveLink('a/b', 'evaluaciones')).toBeNull()
  })

  it('el menú quita el prefijo que ya dice el grupo', () => {
    expect(menuLabel('Pantalla: gold set')).toBe('Gold set')
    expect(menuLabel('Guía: leer una corrida')).toBe('Leer una corrida')
    expect(menuLabel('Glosario de Evaluaciones')).toBe('Glosario de Evaluaciones')
  })

  it('el índice de la página son sus ## y el del glosario, sus términos por orden', () => {
    expect(pageOutline(PAGES['evaluaciones/pantalla-corrida'] ?? '').map((item) => item.anchor)).toEqual([
      'que-ves',
      'paso-1-abre-la-corrida',
      'y-despues',
    ])
    expect(glossaryIndex(PAGES['evaluaciones/glosario'] ?? '').map((item) => item.text)).toEqual(['Cobertura', 'Recall'])
  })
})

describe('qué página abre el botón', () => {
  it('la de la pantalla activa', () => {
    expect(helpTargetFor({ component: 'eval', deskNav: 'evaluaciones' }, INDEX)).toEqual({
      section: 'evaluaciones',
      slug: 'pantalla-corrida',
    })
    expect(helpTargetFor({ component: 'evalNav', deskNav: 'evaluaciones' }, INDEX)).toEqual({
      section: 'evaluaciones',
      slug: 'pantalla-corridas',
    })
  })

  it('sin página para la pestaña, el índice de la sección del menú', () => {
    expect(helpTargetFor({ component: 'review', deskNav: 'evaluaciones' }, INDEX)).toEqual({
      section: 'evaluaciones',
      slug: 'index',
    })
  })

  it('una sección sin ayuda abre la portada con el aviso', () => {
    const target = helpTargetFor({ component: 'review', deskNav: 'reviews' }, INDEX)
    expect(target).toMatchObject({ section: 'inicio', slug: 'index' })
    expect(target.notice).toContain('Reviews aún no tiene ayuda')
    expect(helpTargetFor({ component: 'settings', deskNav: null }, INDEX).notice).toContain('aún no tiene ayuda')
  })
})

describe('el panel de ayuda', () => {
  it('pinta la página con su índice, migas, avisos y siguiente', async () => {
    renderPanel({ section: 'evaluaciones', slug: 'pantalla-corrida' })
    expect(await screen.findByRole('heading', { name: 'Pantalla: corrida', level: 3 })).toBeTruthy()
    expect(await screen.findByText(/Lo calcula/)).toBeTruthy()
    expect(screen.getByText('Para profundizar')).toBeTruthy()
    expect(screen.getByRole('navigation', { name: 'En esta página' })).toBeTruthy()
    expect(document.getElementById('ayuda-paso-1-abre-la-corrida')).not.toBeNull()
    expect(screen.getByRole('button', { name: /Pantalla: corridas/ })).toBeTruthy()
  })

  it('un enlace interno navega y atrás vuelve', async () => {
    renderPanel({ section: 'evaluaciones', slug: 'pantalla-corrida' })
    fireEvent.click(await screen.findByRole('link', { name: 'recall' }))
    expect(await screen.findByRole('heading', { name: 'Glosario', level: 3 })).toBeTruthy()
    await waitFor(() => expect(document.getElementById('ayuda-recall')).not.toBeNull())
    expect(screen.getByRole('navigation', { name: 'Términos del glosario' })).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Atrás' }))
    expect(await screen.findByRole('heading', { name: 'Pantalla: corrida', level: 3 })).toBeTruthy()
  })

  it('abre el glosario en el término pedido y vuelve a él al pedirlo otra vez', async () => {
    const scrolled = Element.prototype.scrollIntoView as unknown as ReturnType<typeof vi.fn>
    const toRecall = () => scrolled.mock.contexts.filter((element) => (element as Element).id === 'ayuda-recall').length
    renderPanel({ section: 'evaluaciones', slug: 'glosario', anchor: 'recall' })
    await waitFor(() => expect(toRecall()).toBe(1))
    const index = screen.getByRole('navigation', { name: 'Términos del glosario' })
    fireEvent.click(within(index).getByText('Recall'))
    await waitFor(() => expect(toRecall()).toBe(2))
  })

  it('enseña el aviso de una sección sin ayuda', async () => {
    renderPanel({ section: 'inicio', slug: 'index', notice: 'Reviews aún no tiene ayuda.' })
    expect(await screen.findByText('Reviews aún no tiene ayuda.')).toBeTruthy()
    expect(await screen.findByText('Bienvenida a la ayuda.')).toBeTruthy()
  })

  it('una página que no existe lo dice', async () => {
    renderPanel({ section: 'evaluaciones', slug: 'no-existe' })
    expect(await screen.findByText('Esa página de la ayuda no existe.')).toBeTruthy()
  })

  it('sin servidor dice que la ayuda lo necesita', async () => {
    harness.get.mockImplementation(() => Promise.reject(new Error('sin red')))
    renderPanel({ section: 'inicio', slug: 'index' })
    expect(await screen.findByText('La ayuda necesita el servidor.')).toBeTruthy()
  })
})

describe('avisos del markdown', () => {
  it('pinta cada tipo de aviso con su título', () => {
    render(
      <HelpMarkdown
        markdown={'> [!TIP]\n> Uno.\n\n> [!WARNING]\n> Dos.\n\n> Una cita normal.'}
        section="evaluaciones"
        onNavigate={() => {}}
      />,
    )
    expect(screen.getByText('Consejo')).toBeTruthy()
    expect(screen.getByText('Atención')).toBeTruthy()
    expect(screen.getByText('Una cita normal.').closest('blockquote')).not.toBeNull()
  })
})

describe('HelpTip', () => {
  it('enseña la definición del glosario y abre su entrada', async () => {
    const open = vi.fn()
    render(
      <HelpProvider value={{ open, openForActive: () => {} }}>
        <HelpTip term="recall" extra="Detalle de la fila.">
          Recall
        </HelpTip>
      </HelpProvider>,
    )
    const anchor = screen.getByText('Recall')
    await waitFor(() => expect(anchor.closest('[data-help-term="recall"]')).not.toBeNull())
    fireEvent.mouseEnter(anchor)
    fireEvent.focus(anchor)
    const more = await screen.findByRole('button', { name: 'Más en el glosario' })
    expect(screen.getByText('Detalle de la fila.')).toBeTruthy()
    fireEvent.click(more)
    expect(open).toHaveBeenCalledWith({ section: 'evaluaciones', slug: 'glosario', anchor: 'recall' })
  })

  it('dentro de un botón, «Más en el glosario» no pulsa el botón', async () => {
    const open = vi.fn()
    const press = vi.fn()
    render(
      <HelpProvider value={{ open, openForActive: () => {} }}>
        <Button onClick={press}>
          <HelpTip term="recall" focusable={false}>
            Medir
          </HelpTip>
        </Button>
      </HelpProvider>,
    )
    const anchor = await waitFor(() => {
      const tip = screen.getByText('Medir').closest('[data-help-term="recall"]')
      expect(tip).not.toBeNull()
      return tip as HTMLElement
    })
    fireEvent.mouseEnter(anchor)
    fireEvent.click(await screen.findByRole('button', { name: 'Más en el glosario' }))
    expect(open).toHaveBeenCalledWith({ section: 'evaluaciones', slug: 'glosario', anchor: 'recall' })
    expect(press).not.toHaveBeenCalled()
  })

  it('sin el término ni detalle, solo el texto', async () => {
    render(<HelpTip term="no-existe">Texto</HelpTip>)
    await waitFor(() => expect(harness.get).toHaveBeenCalled())
    expect(screen.getByText('Texto').closest('[data-help-term]')).toBeNull()
  })
})
