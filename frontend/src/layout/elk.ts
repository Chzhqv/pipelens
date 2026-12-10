/** Auto layout with elkjs: layers from left to right. */
import ELK from 'elkjs/lib/elk.bundled.js'
import type { CanvasEdge, CanvasNode } from '../flow/convert'

const elk = new ELK()

const WIDTH = 220
const HEADER_HEIGHT = 70
const PORT_HEIGHT = 22
const LINE_HEIGHT = 18
const LINE_CHARS = 30

/** The size React Flow measured, or a guess from the number of ports. */
export function sizeOf(node: CanvasNode) {
  const flowNode = node.data.node
  const { inputs = [], outputs = [] } = flowNode
  const summary = flowNode.type === 'step' ? (flowNode.settings.summary ?? '') : ''
  const guess =
    HEADER_HEIGHT +
    PORT_HEIGHT * Math.max(inputs.length, outputs.length) +
    LINE_HEIGHT * Math.ceil(summary.length / LINE_CHARS)
  return { width: node.measured?.width ?? WIDTH, height: node.measured?.height ?? guess }
}

export async function layoutPositions(
  nodes: CanvasNode[],
  edges: CanvasEdge[],
): Promise<Record<string, { x: number; y: number }>> {
  return layoutBoxes(nodes.map((n) => ({ id: n.id, ...sizeOf(n) })), edges)
}

export interface Box {
  id: string
  width: number
  height: number
}

/** The same layout for boxes of a given size (the zoom levels' group boxes and frames). */
export async function layoutBoxes(
  boxes: Box[],
  edges: { id: string; source: string; target: string }[],
): Promise<Record<string, { x: number; y: number }>> {
  const ids = new Set(boxes.map((n) => n.id))
  const graph = await elk.layout({
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': 'RIGHT',
      'elk.spacing.nodeNode': '40',
      'elk.layered.spacing.nodeNodeBetweenLayers': '80',
    },
    children: boxes,
    edges: edges
      .filter((e) => ids.has(e.source) && ids.has(e.target))
      .map((e) => ({ id: e.id, sources: [e.source], targets: [e.target] })),
  })
  return Object.fromEntries((graph.children ?? []).map((c) => [c.id, { x: c.x ?? 0, y: c.y ?? 0 }]))
}
