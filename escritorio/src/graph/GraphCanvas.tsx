import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type MouseEvent as ReactMouseEvent,
  type ReactNode,
} from 'react'
import { ExpandOutlined, ZoomInOutlined, ZoomOutOutlined } from '@ant-design/icons'
import { Button, Switch, Tooltip } from 'antd'
import {
  Background,
  BaseEdge,
  Handle,
  MarkerType,
  Panel,
  Position,
  ReactFlow,
  ReactFlowProvider,
  getSmoothStepPath,
  useReactFlow,
  type Edge,
  type EdgeProps,
  type Node,
  type NodeProps,
  type OnEdgesChange,
  type OnNodesChange,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'

import { PERSONA_H, PERSONA_W, STEP_H, STEP_W } from '@/graph/layout'
import type { NodeMeasure } from '@/graph/nodeMeasures'
import { onlyExecuted, projectGraph } from '@/graph/project'
import type { EdgeRoute, Engine, GraphShape, GraphTrace, Phase, ProjectedGraph } from '@/graph/types'

import './graph.css'

export interface NodeMenuPoint {
  x: number
  y: number
}

export interface GraphCanvasProps {
  motor: Engine
  traza?: GraphTrace | null
  onNodeClick?: (nodeId: string | null) => void
  /** Botón derecho o Mayús+F10 sobre un nodo. Solo la ficha de la review lo usa. */
  onNodeContextMenu?: (nodeId: string, point: NodeMenuPoint) => void
  personas?: readonly string[]
  /** Nodos con los que se compiló el grafo. Sin ella, el mapa del motor. */
  forma?: GraphShape | null
  /** Nodo que el panel tiene abierto. `null` quita la selección del lienzo. */
  elegido?: string | null
  /** Tiempo, tokens y caché de los nodos que ya corrieron. */
  medidas?: Readonly<Record<string, NodeMeasure>>
  /** Cambia al abrir otra ficha: el grafo vuelve al centro. */
  centerKey?: string
}

interface StepData extends Record<string, unknown> {
  label: string
  phase: Phase
  square: boolean
  time: string
  tokens: string
  cached: string
}

type StepNode = Node<StepData, 'step'>

const defaultEdgeOptions = {
  type: 'smoothstep' as const,
  markerEnd: { type: MarkerType.ArrowClosed },
}

const ariaLabelConfig = {
  'node.a11yDescription.default': 'Pulsa Intro o espacio para elegir el nodo.',
  'node.a11yDescription.keyboardDisabled': 'Pulsa Intro o espacio para elegir el nodo.',
}

function StepView({ id, data }: NodeProps<StepNode>) {
  const shape = data.square ? 'graph-node graph-node--square' : 'graph-node'
  return (
    <div className={shape} data-phase={data.phase}>
      <Handle type="target" position={Position.Top} id="in" isConnectable={false} />
      {data.time !== '' ? <div className="graph-node__time">{data.time}</div> : null}
      <div className="graph-node__name">{data.label}</div>
      <div className="graph-node__phase">{data.phase}</div>
      {data.tokens !== '' ? (
        <div className="graph-node__spend">
          <span>{data.tokens}</span>
          <span>{data.cached}</span>
        </div>
      ) : null}
      <Handle type="source" position={Position.Bottom} id="out" isConnectable={false} />
      {id === 'fix_dispatch' ? (
        <Handle type="target" position={Position.Right} id="loop" isConnectable={false} />
      ) : null}
      {id === 'fix_wait' ? (
        <Handle type="source" position={Position.Right} id="loop" isConnectable={false} />
      ) : null}
    </div>
  )
}

function toNodes(
  projected: ProjectedGraph,
  medidas: Readonly<Record<string, NodeMeasure>> | undefined,
): StepNode[] {
  return projected.nodes.map((node) => {
    const width = node.kind === 'persona' ? PERSONA_W : STEP_W
    const height = node.kind === 'persona' ? PERSONA_H : STEP_H
    return {
      id: node.id,
      type: 'step',
      position: { x: node.position.x, y: node.position.y },
      data: {
        label: node.label,
        phase: node.phase,
        square: node.kind === 'persona',
        ...badgeOf(medidas?.[node.id]),
      },
      width,
      height,
      style: { width, height },
      draggable: false,
      connectable: false,
      selectable: true,
      focusable: true,
      deletable: false,
      ariaLabel: badgeLabel(node.label, node.phase, medidas?.[node.id]),
      initialWidth: width,
      initialHeight: height,
    }
  })
}

function toEdges(projected: ProjectedGraph): Edge[] {
  return projected.edges.map((edge) => {
    const loop = edge.source === 'fix_wait' && edge.target === 'fix_dispatch'
    return {
      id: edge.id,
      source: edge.source,
      target: edge.target,
      sourceHandle: loop ? 'loop' : 'out',
      targetHandle: loop ? 'loop' : 'in',
      type: 'ranked',
      className: edge.route ? 'graph-edge--skip' : undefined,
      data: edge.route ? { route: edge.route } : {},
      selectable: false,
      deletable: false,
      reconnectable: false,
      focusable: false,
    }
  })
}

/** Trazo de una arista. El atajo baja por el canal; si el canal queda invertido, el codo recto. */
export function rankedEdgePath(
  sourceX: number,
  sourceY: number,
  targetX: number,
  targetY: number,
  sourcePosition: Position,
  targetPosition: Position,
  route: EdgeRoute | undefined,
): string {
  if (route != null && route.exitY < route.enterY) {
    return `M ${sourceX} ${sourceY} L ${sourceX} ${route.exitY} L ${route.channelX} ${route.exitY} L ${route.channelX} ${route.enterY} L ${targetX} ${route.enterY} L ${targetX} ${targetY}`
  }
  const [straight] = getSmoothStepPath({
    sourceX,
    sourceY,
    targetX,
    targetY,
    sourcePosition,
    targetPosition,
    borderRadius: 8,
  })
  return straight
}

function RankedEdge({
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  data,
  markerEnd,
  style,
}: EdgeProps) {
  const route = (data as { route?: EdgeRoute } | undefined)?.route
  const path = rankedEdgePath(sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, route)
  return <BaseEdge path={path} markerEnd={markerEnd} style={style} />
}

const nodeTypes = { step: StepView }
const edgeTypes = { ranked: RankedEdge }

/** El encaje espera a que el lienzo y al menos un nodo ya tengan tamaño. */
export function shouldCenter(box: { width: number; height: number }, heights: readonly number[]): boolean {
  return box.width >= 8 && box.height >= 8 && heights.some((height) => height > 0)
}

function measuredHeight(node: StepNode): number {
  const height = node.measured?.height
  return typeof height === 'number' && height > 0 ? height : 0
}

function ZoomBar({
  ranOnly,
  onRanOnly,
  showRanOnly,
}: {
  ranOnly: boolean
  onRanOnly: (value: boolean) => void
  showRanOnly: boolean
}) {
  const { zoomIn, zoomOut, fitView } = useReactFlow()
  return (
    <Panel position="top-left" className="graph-canvas__controls nopan nodrag">
      <IconButton label="Acercar" icon={<ZoomInOutlined />} onClick={() => void zoomIn()} />
      <IconButton label="Alejar" icon={<ZoomOutOutlined />} onClick={() => void zoomOut()} />
      <IconButton label="Encajar" icon={<ExpandOutlined />} onClick={() => void fitView({ padding: 0.2 })} />
      {showRanOnly ? (
        <Tooltip title="Solo ejecutados">
          <Switch
            size="small"
            checked={ranOnly}
            onChange={onRanOnly}
            aria-label="Solo ejecutados"
          />
        </Tooltip>
      ) : null}
    </Panel>
  )
}

function IconButton({
  label,
  icon,
  onClick,
}: {
  label: string
  icon: ReactNode
  onClick: () => void
}) {
  return (
    <Tooltip title={label}>
      <Button type="text" size="small" aria-label={label} icon={icon} onClick={onClick} />
    </Tooltip>
  )
}

function badgeOf(measure: NodeMeasure | undefined): { time: string; tokens: string; cached: string } {
  if (measure === undefined) return { time: '', tokens: '', cached: '' }
  const tokens = measure.tokens === 1 ? '1 token' : `${measure.tokens.toLocaleString('es-ES')} tokens`
  const cached = measure.cached === null ? 'caché —' : `caché ${measure.cached.toLocaleString('es-ES')}`
  return { time: measure.time, tokens, cached }
}

function badgeLabel(label: string, phase: Phase, measure: NodeMeasure | undefined): string {
  const badge = badgeOf(measure)
  return [label, phase, badge.time, badge.tokens, badge.cached].filter((part) => part !== '').join(', ')
}

function CanvasBody({
  motor,
  traza,
  onNodeClick,
  onNodeContextMenu,
  personas,
  forma,
  elegido,
  medidas,
  centerKey,
}: GraphCanvasProps) {
  const full = useMemo(
    () => projectGraph(motor, traza, personas, forma),
    [motor, traza, personas, forma],
  )
  const [ranOnly, setRanOnly] = useState(false)
  const cardKey = useRef(centerKey)
  if (cardKey.current !== centerKey) {
    cardKey.current = centerKey
    setRanOnly(false)
  }
  const projected = useMemo(() => (ranOnly ? onlyExecuted(full) : full), [ranOnly, full])
  const [nodes, setNodes] = useState(() => toNodes(projected, medidas))
  const [edges, setEdges] = useState(() => toEdges(projected))
  const chosen = useRef<string | null>(null)

  useEffect(() => {
    setNodes((current) => {
      const selected = new Set(current.filter((node) => node.selected).map((node) => node.id))
      return toNodes(projected, medidas).map((node) =>
        selected.has(node.id) ? { ...node, selected: true } : node,
      )
    })
    setEdges(toEdges(projected))
  }, [projected, medidas])

  const onNodesChange = useCallback<OnNodesChange<StepNode>>((changes) => {
    setNodes((current) => {
      const next = new Map(changes.applyTo(current).map((node) => [node.id, node]))
      return current.map((node) => {
        const updated = next.get(node.id)
        if (!updated) return node
        return {
          ...updated,
          position: node.position,
          draggable: false,
          connectable: false,
          deletable: false,
        }
      })
    })
  }, [])

  const onEdgesChange = useCallback<OnEdgesChange>((changes) => {
    setEdges((current) => {
      const next = new Map(changes.applyTo(current).map((edge) => [edge.id, edge]))
      return current.map((edge) => {
        const updated = next.get(edge.id)
        if (!updated) return edge
        return {
          ...updated,
          source: edge.source,
          target: edge.target,
          sourceHandle: edge.sourceHandle,
          targetHandle: edge.targetHandle,
          data: edge.data,
          type: edge.type,
          className: edge.className,
        }
      })
    })
  }, [])

  useEffect(() => {
    if (elegido === undefined) return
    chosen.current = elegido
    setNodes((current) =>
      current.map((node) =>
        node.selected === (node.id === elegido) ? node : { ...node, selected: node.id === elegido },
      ),
    )
  }, [elegido])

  const choose = useCallback(
    (id: string | null) => {
      if (chosen.current === id) return
      chosen.current = id
      onNodeClick?.(id)
    },
    [onNodeClick],
  )

  const frame = useRef<HTMLDivElement>(null)
  const { fitView } = useReactFlow()
  const fitRef = useRef(fitView)
  fitRef.current = fitView
  const nodesRef = useRef(nodes)
  nodesRef.current = nodes
  const viewKey = `${centerKey ?? ''}::${ranOnly ? 'ran' : 'all'}::${projected.nodes.map((node) => node.id).join(',')}`
  const fittedKey = useRef<string | null>(null)
  const seenKey = useRef(viewKey)
  if (seenKey.current !== viewKey) {
    seenKey.current = viewKey
    fittedKey.current = null
  }
  useEffect(() => {
    const root = frame.current
    if (root == null) return
    const tryFit = () => {
      if (fittedKey.current === viewKey) return
      const ready = shouldCenter(
        { width: root.clientWidth, height: root.clientHeight },
        nodesRef.current.map((node) => measuredHeight(node)),
      )
      if (!ready) return
      fittedKey.current = viewKey
      void fitRef.current({ padding: 0.2, duration: 0 })
    }
    tryFit()
    const observer = new ResizeObserver(tryFit)
    observer.observe(root)
    return () => observer.disconnect()
  }, [viewKey, nodes])

  useEffect(() => {
    const root = frame.current
    if (root === null || onNodeContextMenu === undefined) return
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== 'ContextMenu' && !(event.shiftKey && event.key === 'F10')) return
      const node = (event.target as HTMLElement | null)?.closest('.react-flow__node')
      const id = node?.getAttribute('data-id')
      if (node == null || id == null || id === '') return
      event.preventDefault()
      const rect = node.getBoundingClientRect()
      onNodeContextMenu(id, { x: rect.left + 8, y: rect.bottom })
    }
    root.addEventListener('keydown', onKey)
    return () => root.removeEventListener('keydown', onKey)
  }, [onNodeContextMenu])

  const openMenu = useCallback(
    (event: ReactMouseEvent, nodeId: string) => {
      if (onNodeContextMenu === undefined) return
      event.preventDefault()
      onNodeContextMenu(nodeId, { x: event.clientX, y: event.clientY })
    },
    [onNodeContextMenu],
  )

  return (
    <div ref={frame} style={{ height: '100%', minHeight: 0 }}>
    <ReactFlow
      nodes={nodes}
      edges={edges}
      onNodesChange={onNodesChange}
      onEdgesChange={onEdgesChange}
      nodeTypes={nodeTypes}
      edgeTypes={edgeTypes}
      defaultEdgeOptions={defaultEdgeOptions}
      nodesDraggable={false}
      nodesConnectable={false}
      edgesReconnectable={false}
      elementsSelectable
      nodesFocusable
      edgesFocusable={false}
      selectNodesOnDrag={false}
      selectionKeyCode={null}
      deleteKeyCode={null}
      multiSelectionKeyCode={null}
      fitView
      fitViewOptions={{ padding: 0.15 }}
      onlyRenderVisibleElements={false}
      ariaLabelConfig={ariaLabelConfig}
      onNodeClick={(_event, node) => choose(node.id)}
      onNodeContextMenu={(event, node) => openMenu(event, node.id)}
      onPaneClick={() => choose(null)}
      onSelectionChange={({ nodes: selected }) => {
        const picked = selected[0]
        if (picked) choose(picked.id)
        else choose(null)
      }}
    >
      <ZoomBar ranOnly={ranOnly} onRanOnly={setRanOnly} showRanOnly={traza != null} />
      <Background color="var(--ant-color-border-secondary)" />
    </ReactFlow>
    </div>
  )
}

export function GraphCanvas(props: GraphCanvasProps) {
  return (
    <div className="graph-canvas" style={{ minHeight: 0, height: '100%' }}>
      <ReactFlowProvider>
        <CanvasBody {...props} />
      </ReactFlowProvider>
    </div>
  )
}
