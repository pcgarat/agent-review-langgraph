import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Background,
  Handle,
  MarkerType,
  Panel,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Edge,
  type Node,
  type NodeProps,
  type OnEdgesChange,
  type OnNodesChange,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'

import { projectGraph } from '@/graph/project'
import type { Engine, GraphTrace, Phase, ProjectedGraph } from '@/graph/types'

import './graph.css'

export interface GraphCanvasProps {
  motor: Engine
  traza?: GraphTrace | null
  onNodeClick?: (nodeId: string) => void
  personas?: readonly string[]
}

interface StepData extends Record<string, unknown> {
  label: string
  phase: Phase
  personas: string[]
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
  return (
    <div className="graph-node" data-phase={data.phase}>
      <Handle type="target" position={Position.Top} id="in" isConnectable={false} />
      <div className="graph-node__name">{data.label}</div>
      <div className="graph-node__phase">{data.phase}</div>
      {data.personas.length > 0 ? (
        <ul className="graph-node__personas">
          {data.personas.map((name) => (
            <li key={name}>{name}</li>
          ))}
        </ul>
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

function toNodes(projected: ProjectedGraph): StepNode[] {
  return projected.nodes.map((node) => ({
    id: node.id,
    type: 'step',
    position: { x: node.position.x, y: node.position.y },
    data: {
      label: node.label,
      phase: node.phase,
      personas: [...node.personas],
    },
    draggable: false,
    connectable: false,
    selectable: true,
    focusable: true,
    deletable: false,
    ariaLabel: `${node.label}, ${node.phase}`,
    initialWidth: 200,
  }))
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
      selectable: false,
      deletable: false,
      reconnectable: false,
      focusable: false,
    }
  })
}

const nodeTypes = { step: StepView }

function ZoomBar() {
  const { zoomIn, zoomOut, fitView } = useReactFlow()
  return (
    <Panel position="top-left" className="graph-canvas__controls nopan nodrag">
      <button type="button" aria-label="Acercar" onClick={() => void zoomIn()}>
        Acercar
      </button>
      <button type="button" aria-label="Alejar" onClick={() => void zoomOut()}>
        Alejar
      </button>
      <button type="button" aria-label="Encajar" onClick={() => void fitView({ padding: 0.15 })}>
        Encajar
      </button>
    </Panel>
  )
}

function CanvasBody({ motor, traza, onNodeClick, personas }: GraphCanvasProps) {
  const projected = useMemo(
    () => projectGraph(motor, traza, personas),
    [motor, traza, personas],
  )
  const [nodes, setNodes] = useState(() => toNodes(projected))
  const [edges, setEdges] = useState(() => toEdges(projected))
  const chosen = useRef<string | null>(null)

  useEffect(() => {
    setNodes((current) => {
      const selected = new Set(current.filter((node) => node.selected).map((node) => node.id))
      return toNodes(projected).map((node) =>
        selected.has(node.id) ? { ...node, selected: true } : node,
      )
    })
    setEdges(toEdges(projected))
  }, [projected])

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
        }
      })
    })
  }, [])

  const choose = useCallback(
    (id: string) => {
      if (chosen.current === id) return
      chosen.current = id
      onNodeClick?.(id)
    },
    [onNodeClick],
  )

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      onNodesChange={onNodesChange}
      onEdgesChange={onEdgesChange}
      nodeTypes={nodeTypes}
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
      onSelectionChange={({ nodes: selected }) => {
        const picked = selected[0]
        if (picked) choose(picked.id)
      }}
    >
      <ZoomBar />
      <Background color="var(--ant-color-border-secondary)" />
    </ReactFlow>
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
