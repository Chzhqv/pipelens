/** Auto layout with elkjs: layers from left to right. */
import ELK from 'elkjs/lib/elk.bundled.js'
import type { CanvasEdge, CanvasNode } from '../flow/convert'

const elk = new ELK()

const WIDTH = 220
const HEADER_HEIGHT = 70
const PORT_HEIGHT = 22

/** The size React Flow measured, or a guess from the number of ports. */
function sizeOf(node: CanvasNode) {
  const { inputs = [], outputs = [] } = node.data.node
  return {
    width: node.measured?.width ?? WIDTH,
    height: node.measured?.height ?? HEADER_HEIGHT + PORT_HEIGHT * Math.max(inputs.length, outputs.length),
  }
}

export async function layoutPositions(
  nodes: CanvasNode[],
  edges: CanvasEdge[],
): Promise<Record<string, { x: number; y: number }>> {
  const ids = new Set(nodes.map((n) => n.id))
  const graph = await elk.layout({
    id: 'root',
    layoutOptions: {
      'elk.algorithm': 'layered',
      'elk.direction': 'RIGHT',
      'elk.spacing.nodeNode': '40',
      'elk.layered.spacing.nodeNodeBetweenLayers': '80',
    },
    children: nodes.map((n) => ({ id: n.id, ...sizeOf(n) })),
    edges: edges
      .filter((e) => ids.has(e.source) && ids.has(e.target))
      .map((e) => ({ id: e.id, sources: [e.source], targets: [e.target] })),
  })
  return Object.fromEntries((graph.children ?? []).map((c) => [c.id, { x: c.x ?? 0, y: c.y ?? 0 }]))
}
