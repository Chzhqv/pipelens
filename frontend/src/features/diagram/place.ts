/** Places the boxes in layers from top to bottom, so that callers stand above what they call, and routes the arrows. */
import ELK, { type ElkNode } from 'elkjs/lib/elk.bundled.js'
import { callersFirst } from '../../model/order'
import type { Box, Drawing } from './boxes'

export interface Placed {
  width: number
  height: number
  boxes: Array<{ x: number; y: number; width: number; height: number }>
  /** SVG path and label place per arrow. */
  arrows: Array<{ path: string; x: number; y: number }>
}

const elk = new ELK()
const CORNER = 7
/** The box shows around the window inside it, so that a run can light it up. */
const RIM = 4

type Point = { x: number; y: number }

/** A path of straight pieces with soft corners. */
export function softPath(points: Point[]): string {
  let path = `M${points[0].x} ${points[0].y}`
  for (let i = 1; i < points.length - 1; i++) {
    const [before, at, after] = [points[i - 1], points[i], points[i + 1]]
    const r = Math.min(CORNER, Math.hypot(at.x - before.x, at.y - before.y) / 2, Math.hypot(after.x - at.x, after.y - at.y) / 2)
    const toward = (p: Point) => {
      const far = Math.hypot(p.x - at.x, p.y - at.y) || 1
      return `${(at.x + ((p.x - at.x) / far) * r).toFixed(1)} ${(at.y + ((p.y - at.y) / far) * r).toFixed(1)}`
    }
    path += `L${toward(before)}Q${at.x.toFixed(1)} ${at.y.toFixed(1)} ${toward(after)}`
  }
  const end = points.at(-1)!
  return `${path}L${end.x} ${end.y}`
}

export async function place(drawing: Drawing): Promise<Placed> {
  const size = ({ name, detail, around, list }: Box) => list ? { width: list.width + RIM * 2, height: list.height + RIM * 2 } : ({ width: Math.min(250, 34 + Math.max(name.length * 7.7, detail.length * 6.1)), height: around ? 34 : 52 })
  const seat = new Map(drawing.boxes.map((box, i) => [box.id, i]))
  const calls = drawing.boxes.map(() => drawing.boxes.map(() => 0))
  // An import without a call says little about who stands above whom.
  for (const arrow of drawing.arrows) calls[seat.get(arrow.from)!][seat.get(arrow.to)!] = arrow.calls || 0.1
  const sizes = drawing.boxes.map(size)
  const children = callersFirst(drawing.boxes.map((_, i) => i), calls).map((i) => ({ id: drawing.boxes[i].id, ...sizes[i] }))
  const graph: ElkNode = await elk.layout({
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered', 'elk.direction': 'DOWN', 'elk.edgeRouting': 'ORTHOGONAL',
      'elk.spacing.nodeNode': '34', 'elk.layered.spacing.nodeNodeBetweenLayers': '58', 'elk.spacing.edgeNode': '16', 'elk.spacing.edgeEdge': '9',
      'elk.layered.spacing.edgeNodeBetweenLayers': '16', 'elk.layered.spacing.edgeEdgeBetweenLayers': '9',
      'elk.layered.nodePlacement.strategy': 'BRANDES_KOEPF', 'elk.layered.nodePlacement.bk.fixedAlignment': 'BALANCED',
      'elk.layered.cycleBreaking.strategy': 'MODEL_ORDER', 'elk.spacing.componentComponent': '44', 'elk.aspectRatio': '1.2',
    },
    children,
    edges: drawing.arrows.map((arrow, i) => ({ id: `${i}`, sources: [arrow.from], targets: [arrow.to] })),
  })
  const at = new Map((graph.children ?? []).map((c) => [c.id, c]))
  const routes = new Map((graph.edges ?? []).map((edge) => [edge.id, edge.sections?.[0]]))
  return {
    width: graph.width ?? 0,
    height: graph.height ?? 0,
    boxes: drawing.boxes.map((box, i) => ({ x: at.get(box.id)?.x ?? 0, y: at.get(box.id)?.y ?? 0, ...sizes[i] })),
    arrows: drawing.arrows.map((_, i) => {
      const section = routes.get(`${i}`)
      if (!section) return { path: '', x: 0, y: 0 }
      const points = [section.startPoint, ...(section.bendPoints ?? []), section.endPoint]
      const last = points.at(-2)!
      return { path: softPath(points), x: (points.at(-1)!.x + last.x) / 2, y: (points.at(-1)!.y + last.y) / 2 }
    }),
  }
}
