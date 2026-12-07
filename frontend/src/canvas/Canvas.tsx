/** The React Flow canvas, wired to the flow store. */
import {
  Background,
  type Connection,
  Controls,
  type IsValidConnection,
  ReactFlow,
  useReactFlow,
} from '@xyflow/react'
import '@xyflow/react/dist/base.css'
import { type DragEvent, useMemo } from 'react'
import type { CanvasEdge, CanvasNode } from '../flow/convert'
import { PIPELINE_NODE_TYPES, type PipelineNodeType } from '../flow/model'
import { useRunStore } from '../run/runStore'
import { useFlowStore } from '../store/flowStore'
import { connectionProblem } from './connect'
import { styleEdges } from './edgeStyle'
import { nodeTypes } from './nodeTypes'
import { DRAG_TYPE } from './Palette'

const isValidConnection: IsValidConnection<CanvasEdge> = (connection) => {
  const { nodes, edges } = useFlowStore.getState()
  return connectionProblem(nodes, edges, connection) === null
}

const onConnect = (connection: Connection) => useFlowStore.getState().connect(connection)

/** Delete through the store, so one key press is one undo step. */
async function onBeforeDelete({ nodes, edges }: { nodes: CanvasNode[]; edges: CanvasEdge[] }) {
  useFlowStore.getState().remove(
    nodes.map((n) => n.id),
    edges.map((e) => e.id),
  )
  return false
}

/** Edges with a validation problem are painted red; edges that carried a value animate. */
function useStyledEdges(): CanvasEdge[] {
  const edges = useFlowStore((s) => s.edges)
  const problems = useFlowStore((s) => s.problems)
  const flowId = useFlowStore((s) => s.doc.id)
  const runNodes = useRunStore((s) => (s.flowId === flowId ? s.view.nodes : undefined))
  return useMemo(() => styleEdges(edges, problems, runNodes), [edges, problems, runNodes])
}

function useDropNode() {
  const { screenToFlowPosition } = useReactFlow()
  return (event: DragEvent) => {
    event.preventDefault()
    const type = event.dataTransfer.getData(DRAG_TYPE) as PipelineNodeType
    if (!PIPELINE_NODE_TYPES.includes(type)) return
    const position = screenToFlowPosition({ x: event.clientX, y: event.clientY })
    useFlowStore.getState().addNode(type, position)
  }
}

export function Canvas({ readOnly }: { readOnly: boolean }) {
  const nodes = useFlowStore((s) => s.nodes)
  const edges = useStyledEdges()
  const flowId = useFlowStore((s) => s.doc.id)
  const { onNodesChange, onEdgesChange, pushHistory } = useFlowStore.getState()
  const onDrop = useDropNode()

  return (
    <div className="canvas" onDrop={readOnly ? undefined : onDrop} onDragOver={(e) => e.preventDefault()}>
      <ReactFlow
        key={flowId}
        nodes={nodes}
        edges={edges}
        nodeTypes={nodeTypes}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeDragStart={pushHistory}
        onSelectionDragStart={pushHistory}
        onConnect={onConnect}
        isValidConnection={isValidConnection}
        onBeforeDelete={onBeforeDelete}
        nodesConnectable={!readOnly}
        deleteKeyCode={readOnly ? null : ['Backspace', 'Delete']}
        fitView
        fitViewOptions={{ maxZoom: 1 }}
      >
        <Background />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  )
}
