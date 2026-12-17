/**
 * Flow <-> React Flow.
 *
 * Each canvas node keeps the whole flow node in `data.node`, and each canvas edge keeps
 * the flow edge in `data.edge`, so nothing is lost on the way back. React Flow owns the
 * node position and the edge ends; those are copied back over the stored values.
 */
import type { Edge as RfEdge, Node as RfNode } from '@xyflow/react'
import type { FlowDoc, FlowEdge, FlowNode } from './model'
import type { Flow } from '../../shared/api/types.gen'

export type CanvasNode = RfNode<{ node: FlowNode }>
export type CanvasEdge = RfEdge<{ edge: FlowEdge }>

export interface Canvas {
  doc: FlowDoc
  nodes: CanvasNode[]
  edges: CanvasEdge[]
}

export function toCanvasNode(node: FlowNode): CanvasNode {
  return { id: node.id, type: node.type, position: { ...node.position }, data: { node } }
}

export function toCanvasEdge(edge: FlowEdge): CanvasEdge {
  return {
    id: edge.id,
    source: edge.source,
    sourceHandle: edge.sourceHandle ?? null,
    target: edge.target,
    targetHandle: edge.targetHandle ?? null,
    data: { edge },
  }
}

export function flowToCanvas(flow: Flow): Canvas {
  const { nodes, edges = [], ...doc } = flow
  return { doc, nodes: nodes.map(toCanvasNode), edges: edges.map(toCanvasEdge) }
}

function toFlowNode(node: CanvasNode): FlowNode {
  const { x, y } = node.position
  return { ...node.data.node, position: { x, y } }
}

function toFlowEdge(edge: CanvasEdge): FlowEdge {
  const result: FlowEdge = { ...edge.data!.edge, id: edge.id, source: edge.source, target: edge.target }
  if (edge.sourceHandle) result.sourceHandle = edge.sourceHandle
  if (edge.targetHandle) result.targetHandle = edge.targetHandle
  return result
}

export function canvasToFlow({ doc, nodes, edges }: Canvas): Flow {
  return { ...doc, nodes: nodes.map(toFlowNode), edges: edges.map(toFlowEdge) }
}
