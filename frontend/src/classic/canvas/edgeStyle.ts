/** How edges look: "calls" arrows on maps, validation problems, the flow of a run, and a recorded run's overlay. */
import { MarkerType } from '@xyflow/react'
import type { CanvasEdge } from '../flow/convert'
import type { FlowError } from '../../shared/api/types.gen'
import { missedEdges, overlayMark } from '../recording/overlay'
import type { Overlay } from '../recording/types'
import type { NodeRun } from '../run/reducer'

/** What a walkthrough adds to the map's edges: the edge the dot is on, and the ones it used before. */
export interface EdgeTourState {
  activeEdge: string | null
  visitedEdges: ReadonlySet<string>
}

/** True if the edge's source finished and actually produced a value on that port. */
function carriedValue(edge: CanvasEdge, nodes: Record<string, NodeRun>): boolean {
  const source = nodes[edge.source]
  if (source?.status !== 'done' || nodes[edge.target]?.status === 'skipped') return false
  // A condition node only returns the branch it took.
  return edge.sourceHandle != null && edge.sourceHandle in (source.outputs ?? {})
}

/**
 * An arrow from caller to callee; dashed when the importer is not sure. Drawn by the "tour"
 * edge type, which looks the same as the default edge until a walkthrough uses it.
 */
function callsArrow(edge: CanvasEdge, tour: EdgeTourState | undefined, overlay: Overlay | null | undefined): CanvasEdge {
  const sure = (edge.data?.edge.confidence ?? 'exact') === 'exact'
  const classes = ['edge-calls', !sure && 'edge-uncertain']
  if (tour?.activeEdge === edge.id) classes.push('edge-tour-active')
  else if (tour?.visitedEdges.has(edge.id)) classes.push('edge-tour-visited')
  const mark = overlay ? overlayMark(edge.id, overlay) : null
  if (mark) classes.push(mark.className)
  const arrow: CanvasEdge = { ...edge, type: 'tour', markerEnd: { type: MarkerType.ArrowClosed }, className: classes.filter(Boolean).join(' ') }
  return mark?.label ? { ...arrow, label: mark.label } : arrow
}

export function styleEdges(
  edges: CanvasEdge[],
  problems: FlowError[],
  runNodes: Record<string, NodeRun> | undefined,
  tour?: EdgeTourState,
  /** A recorded run's overlay: used, unused and missed arrows. Missed ones are added here, for drawing only. */
  overlay?: Overlay | null,
): CanvasEdge[] {
  const bad = new Set(problems.map((p) => p.edge_id))
  const styled = edges.map((edge) => {
    if (edge.data?.edge.kind === 'calls') return callsArrow(edge, tour, overlay)
    if (bad.has(edge.id)) return { ...edge, className: 'edge-invalid' }
    if (runNodes && carriedValue(edge, runNodes)) return { ...edge, animated: true, className: 'edge-active' }
    return edge
  })
  return overlay ? [...styled, ...missedEdges(overlay)] : styled
}
