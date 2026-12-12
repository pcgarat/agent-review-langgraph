import { readFileSync } from 'node:fs'

import { fireEvent, render, screen } from '@testing-library/react'
import { Position } from '@xyflow/react'
import { ConfigProvider } from 'antd'

import { GraphCanvas, rankedEdgePath, shouldCenter, type GraphCanvasProps } from '@/graph/GraphCanvas'

class DOMMatrixReadOnlyStub {
  m22: number

  constructor(transform?: string) {
    this.m22 = transform === 'none' ? 1 : 1
  }
}

globalThis.DOMMatrixReadOnly = DOMMatrixReadOnlyStub as unknown as typeof DOMMatrixReadOnly

class ResizeObserverStub implements ResizeObserver {
  constructor(private readonly notify: ResizeObserverCallback) {}

  observe(target: Element) {
    this.notify(
      [
        {
          target,
          contentRect: new DOMRect(0, 0, 800, 600),
          borderBoxSize: [{ inlineSize: 800, blockSize: 600 }],
          contentBoxSize: [{ inlineSize: 800, blockSize: 600 }],
          devicePixelContentBoxSize: [{ inlineSize: 800, blockSize: 600 }],
        },
      ],
      this,
    )
  }

  unobserve() {}

  disconnect() {}
}

globalThis.ResizeObserver = ResizeObserverStub as unknown as typeof ResizeObserver

function px(value: string): number {
  const parsed = Number.parseFloat(value)
  return Number.isFinite(parsed) ? parsed : 0
}

// jsdom deja offsetWidth en 0 y React Flow no mide asas ni pinta aristas.
Object.defineProperty(HTMLElement.prototype, 'offsetWidth', {
  configurable: true,
  get() {
    return px(this.style?.width ?? '')
  },
})
Object.defineProperty(HTMLElement.prototype, 'offsetHeight', {
  configurable: true,
  get() {
    return px(this.style?.height ?? '')
  },
})

function translated(id: string): { x: number; y: number } {
  const node = document.querySelector(`.react-flow__node[data-id="${id}"]`)
  const style = node?.getAttribute('style') ?? ''
  const match = /translate\(([-\d.]+)px,\s*([-\d.]+)px\)/.exec(style)
  return { x: Number(match?.[1] ?? NaN), y: Number(match?.[2] ?? NaN) }
}

function renderCanvas(props: Partial<GraphCanvasProps> = {}) {
  return render(
    <ConfigProvider>
      <div style={{ width: 800, height: 600 }}>
        <GraphCanvas motor="llm" {...props} />
      </div>
    </ConfigProvider>,
  )
}

describe('encaje del grafo', () => {
  it('espera a que el lienzo y un nodo ya midan', () => {
    expect(shouldCenter({ width: 800, height: 600 }, [0, 0])).toBe(false)
    expect(shouldCenter({ width: 4, height: 600 }, [48])).toBe(false)
    expect(shouldCenter({ width: 800, height: 0 }, [48])).toBe(false)
    expect(shouldCenter({ width: 800, height: 600 }, [0, 48])).toBe(true)
  })
})

describe('lienzo del grafo', () => {
  it('no deja arrastrar los nodos y sí los deja elegir', () => {
    renderCanvas()
    const nodes = document.querySelectorAll('.react-flow__node')
    expect(nodes.length).toBe(17)
    for (const node of nodes) {
      expect(node.className).not.toMatch(/\bdraggable\b/)
      expect(node.className).toMatch(/\bselectable\b/)
      expect(node).toHaveAttribute('tabindex', '0')
    }
  })

  it('ofrece acercar, alejar y encajar como iconos', async () => {
    renderCanvas()
    for (const name of ['Acercar', 'Alejar', 'Encajar']) {
      const button = screen.getByRole('button', { name })
      fireEvent.click(button)
      expect(button).toBeEnabled()
      expect(button).not.toHaveTextContent(name)
    }
    expect(screen.queryByRole('switch', { name: 'Solo ejecutados' })).not.toBeInTheDocument()
    fireEvent.mouseEnter(screen.getByRole('button', { name: 'Encajar' }))
    expect(await screen.findByRole('tooltip')).toHaveTextContent('Encajar')
  })

  it('el interruptor deja solo los nodos que se ejecutaron', () => {
    renderCanvas({
      traza: {
        state: 'completed',
        nodes: [{ name: 'scope' }],
        next: [],
      },
    })
    expect(screen.getByLabelText('Fusión, apagado')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('switch', { name: 'Solo ejecutados' }))
    expect(screen.queryByLabelText(/Fusión/)).not.toBeInTheDocument()
    expect(screen.getByLabelText('Alcance, hecho')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('switch', { name: 'Solo ejecutados' }))
    expect(screen.getByLabelText('Fusión, apagado')).toBeInTheDocument()
  })

  it('avisa qué nodo se elige con el teclado', () => {
    const onNodeClick = vi.fn()
    renderCanvas({ onNodeClick })
    fireEvent.keyDown(screen.getByLabelText('Alcance, pendiente'), { key: 'Enter' })
    expect(onNodeClick).toHaveBeenCalledWith('scope')
  })

  it('el botón derecho y Mayús+F10 avisan el nodo', () => {
    const onNodeContextMenu = vi.fn()
    renderCanvas({ onNodeContextMenu })
    fireEvent.contextMenu(screen.getByLabelText('Alcance, pendiente'))
    expect(onNodeContextMenu).toHaveBeenCalledWith('scope', expect.objectContaining({ x: expect.any(Number), y: expect.any(Number) }))
    fireEvent.keyDown(screen.getByLabelText('Alcance, pendiente'), { key: 'F10', shiftKey: true })
    expect(onNodeContextMenu).toHaveBeenLastCalledWith('scope', expect.objectContaining({ x: expect.any(Number), y: expect.any(Number) }))
  })

  it('avisa qué nodo se elige con el puntero', () => {
    const onNodeClick = vi.fn()
    renderCanvas({ onNodeClick })
    fireEvent.click(screen.getByLabelText('Alcance, pendiente'))
    expect(onNodeClick).toHaveBeenCalledWith('scope')
  })

  it('pinta cada persona como un cuadrado y deja elegirla sola', () => {
    const onNodeClick = vi.fn()
    renderCanvas({
      traza: {
        state: 'in_progress',
        nodes: [{ name: 'scope' }],
        next: ['reviewer'],
        running: ['reviewer'],
        reviewers: [
          { name: 'correctness', executed: null },
          { name: 'security', executed: false },
        ],
      },
      personas: ['correctness', 'security'],
      onNodeClick,
    })
    expect(screen.getByLabelText('Alcance, hecho')).toBeInTheDocument()
    expect(screen.queryByLabelText('Revisor, en curso')).not.toBeInTheDocument()
    const ran = screen.getByLabelText('Corrección, en curso')
    const skipped = screen.getByLabelText('Seguridad, apagado')
    expect(ran.querySelector('.graph-node--square')).toBeTruthy()
    expect(skipped.querySelector('.graph-node--square')).toHaveAttribute('data-phase', 'apagado')
    fireEvent.click(ran)
    expect(onNodeClick).toHaveBeenCalledWith('correctness')
    expect(document.querySelectorAll('.react-flow__node').length).toBe(18)
  })

  it('pinta el tiempo arriba y los tokens con la caché abajo', () => {
    renderCanvas({
      traza: {
        state: 'completed',
        nodes: [{ name: 'scope' }],
        next: [],
      },
      medidas: {
        scope: { time: '4 s', tokens: 12, cached: 3 },
      },
    })
    const node = screen.getByLabelText('Alcance, hecho, 4 s, 12 tokens, caché 3')
    expect(node).toHaveTextContent('4 s')
    expect(node).toHaveTextContent('12 tokens')
    expect(node).toHaveTextContent('caché 3')
  })

  it('coloca la columna del orquestador de arriba abajo y costuras a la derecha', () => {
    renderCanvas({
      personas: ['correctness', 'security', 'arch'],
    })
    expect(screen.getByText('Profundidad')).toBeInTheDocument()
    expect(screen.getByText('Selección')).toBeInTheDocument()
    expect(screen.getByText('Soluciones')).toBeInTheDocument()
    const depth = translated('depth')
    const intent = translated('intent')
    const select = translated('select')
    const correctness = translated('correctness')
    const arch = translated('arch')
    const seams = translated('seams')
    expect(intent.y).toBeGreaterThan(depth.y + 100)
    expect(select.y).toBeGreaterThan(intent.y + 100)
    expect(correctness.y).toBeGreaterThan(select.y + 100)
    expect(seams.y).toBe(correctness.y)
    expect(seams.x).toBeGreaterThan(arch.x + 120)
    const skip = document.querySelector('[data-testid="rf__edge-depth->correctness"]')
    const direct = document.querySelector('[data-testid="rf__edge-select->correctness"]')
    expect(skip).toHaveClass('graph-edge--skip')
    expect(direct).not.toHaveClass('graph-edge--skip')
    const path = skip?.querySelector('.react-flow__edge-path')?.getAttribute('d') ?? ''
    const channel = Math.min(...path.match(/-?\d+(\.\d+)?/g)!.map(Number))
    expect(channel).toBeLessThan(depth.x)
  })

  it('el motor claude no dibuja verificación ni arreglos', () => {
    renderCanvas({ motor: 'claude' })
    expect(screen.queryByText('Verificación')).not.toBeInTheDocument()
    expect(screen.queryByText('Arreglos')).not.toBeInTheDocument()
    expect(screen.getByText('Sello')).toBeInTheDocument()
    expect(document.querySelectorAll('.react-flow__node').length).toBe(7)
  })

  it('el contenedor puede encogerse y no escribe color en hexadecimal', () => {
    renderCanvas()
    const root = document.querySelector('.graph-canvas')
    expect(root).toHaveStyle({ minHeight: '0', height: '100%' })
    const css = readFileSync('src/graph/graph.css', 'utf8')
    const source = readFileSync('src/graph/GraphCanvas.tsx', 'utf8')
    expect(css).toMatch(/min-height:\s*0/)
    expect(css).toMatch(/height:\s*100%/)
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}/)
    expect(source).not.toMatch(/#[0-9a-fA-F]{3,8}/)
    expect(css).toMatch(/graph-edge--skip[\s\S]*stroke-dasharray:\s*5 4/)
  })

  it('el atajo invertido vuelve al codo recto', () => {
    const straight = rankedEdgePath(10, 20, 10, 80, Position.Bottom, Position.Top, {
      channelX: -40,
      exitY: 90,
      enterY: 40,
    })
    const around = rankedEdgePath(10, 20, 30, 200, Position.Bottom, Position.Top, {
      channelX: -40,
      exitY: 40,
      enterY: 180,
    })
    expect(straight).not.toContain('-40')
    expect(around).toContain('-40')
    expect(around.startsWith('M 10 20')).toBe(true)
  })
})
