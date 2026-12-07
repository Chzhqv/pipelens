/** Extra classes for edges: validation problems and the flow of a run. */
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

export function styleEdges(
  edges: CanvasEdge[],
  problems: FlowError[],
  runNodes: Record<string, NodeRun> | undefined,
): CanvasEdge[] {
  const bad = new Set(problems.map((p) => p.edge_id))
  return edges.map((edge) => {
    if (bad.has(edge.id)) return { ...edge, className: 'edge-invalid' }
    if (runNodes && carriedValue(edge, runNodes)) return { ...edge, animated: true, className: 'edge-active' }
    return edge
  })
}
