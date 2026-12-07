/** How edges look: "calls" arrows on maps, validation problems, and the flow of a run. */
import { MarkerType } from '@xyflow/react'
import type { CanvasEdge } from '../flow/convert'
import type { FlowError } from '../flow/types.gen'
import type { NodeRun } from '../run/reducer'

/** True if the edge's source finished and actually produced a value on that port. */
function carriedValue(edge: CanvasEdge, nodes: Record<string, NodeRun>): boolean {
  const source = nodes[edge.source]
  if (source?.status !== 'done' || nodes[edge.target]?.status === 'skipped') return false
  // A condition node only returns the branch it took.
  return edge.sourceHandle != null && edge.sourceHandle in (source.outputs ?? {})
}

/** An arrow from caller to callee; dashed when the importer is not sure. */
function callsArrow(edge: CanvasEdge): CanvasEdge {
  const sure = (edge.data?.edge.confidence ?? 'exact') === 'exact'
  return { ...edge, markerEnd: { type: MarkerType.ArrowClosed }, className: sure ? 'edge-calls' : 'edge-calls edge-uncertain' }
}

export function styleEdges(
  edges: CanvasEdge[],
  problems: FlowError[],
  runNodes: Record<string, NodeRun> | undefined,
): CanvasEdge[] {
  const bad = new Set(problems.map((p) => p.edge_id))
  return edges.map((edge) => {
    if (edge.data?.edge.kind === 'calls') return callsArrow(edge)
    if (bad.has(edge.id)) return { ...edge, className: 'edge-invalid' }
    if (runNodes && carriedValue(edge, runNodes)) return { ...edge, animated: true, className: 'edge-active' }
    return edge
  })
}
