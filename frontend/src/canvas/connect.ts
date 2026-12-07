/** May this connection be made? Used by the canvas while the user drags an edge. */
import type { CanvasEdge, CanvasNode } from '../flow/convert'
import { portCompatible } from '../flow/ports'

export interface ConnectionEnds {
  source: string
  sourceHandle?: string | null
  target: string
  targetHandle?: string | null
}

/** True when `from` can already be reached from `start` by following edges. */
function reaches(edges: CanvasEdge[], start: string, from: string): boolean {
  const seen = new Set<string>()
  const todo = [start]
  while (todo.length > 0) {
    const id = todo.pop()!
    if (id === from) return true
    if (seen.has(id)) continue
    seen.add(id)
    todo.push(...edges.filter((e) => e.source === id).map((e) => e.target))
  }
  return false
}

/** Why the connection is not allowed, or null when it is fine. */
export function connectionProblem(nodes: CanvasNode[], edges: CanvasEdge[], ends: ConnectionEnds): string | null {
  const source = nodes.find((n) => n.id === ends.source)?.data.node
  const target = nodes.find((n) => n.id === ends.target)?.data.node
  const out = source?.outputs?.find((p) => p.name === ends.sourceHandle)
  const input = target?.inputs?.find((p) => p.name === ends.targetHandle)
  if (!out || !input) return 'Connect an output port to an input port.'

  if (!portCompatible(out.type ?? 'any', input.type ?? 'any')) {
    return `Cannot connect ${out.type ?? 'any'} to ${input.type ?? 'any'}.`
  }
  if (edges.some((e) => e.target === ends.target && e.targetHandle === ends.targetHandle)) {
    return `Input '${input.name}' already has an edge.`
  }
  if (reaches(edges, ends.target, ends.source)) return 'That would make a loop.'
  return null
}

/** One end of an edge being dragged, as React Flow describes it. */
export interface DraggedHandle {
  nodeId: string
  id?: string | null
  type: 'source' | 'target'
}

/** Why dropping an edge from `from` onto `to` is refused. The drag may start at either end. */
export function refusalReason(
  nodes: CanvasNode[],
  edges: CanvasEdge[],
  from: DraggedHandle,
  to: DraggedHandle,
): string | null {
  if (from.type === to.type) return 'Connect an output port to an input port.'
  const [out, into] = from.type === 'source' ? [from, to] : [to, from]
  return connectionProblem(nodes, edges, {
    source: out.nodeId,
    sourceHandle: out.id,
    target: into.nodeId,
    targetHandle: into.id,
  })
}
