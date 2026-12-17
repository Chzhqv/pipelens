/**
 * Layout of the group view: the existing auto layout, run on the boxes that are shown. An open
 * group is laid out inside first, and then takes part in the level above as one box the size of
 * its frame. Positions live in the view only; the flow's stored positions are never changed.
 */
import type { CanvasEdge, CanvasNode } from '../flow/convert'
import { type Box, layoutBoxes, sizeOf } from '../layout/elk'
import { childrenOf, directChild, type GroupModel } from './groups'

/** A collapsed group's box. */
export const GROUP_BOX = { width: 240, height: 96 }
/** Space around the steps in an open group's frame, and its title bar. */
export const FRAME_PAD = 24
export const FRAME_HEADER = 40

export interface GroupLayout {
  /** Top-level items: flow coordinates. Items inside a frame: relative to the frame. */
  positions: Record<string, { x: number; y: number }>
  /** The size of each open group's frame. */
  frames: Record<string, { width: number; height: number }>
}

type Place = (boxes: Box[], links: { id: string; source: string; target: string }[]) => Promise<Record<string, { x: number; y: number }>>

/** Boxes in rows, for the first moment before the real layout is ready (and for tests of the shape). */
export const gridPlace: Place = async (boxes) => {
  const columns = Math.max(1, Math.ceil(Math.sqrt(boxes.length)))
  return Object.fromEntries(boxes.map((b, i) => [b.id, { x: (i % columns) * (GROUP_BOX.width + 80), y: Math.floor(i / columns) * (GROUP_BOX.height + 40) }]))
}

export async function layoutGroups(
  model: GroupModel,
  open: ReadonlySet<string>,
  nodes: CanvasNode[],
  edges: CanvasEdge[],
  place: Place = layoutBoxes,
): Promise<GroupLayout> {
  const result: GroupLayout = { positions: {}, frames: {} }
  const byId = new Map(nodes.map((n) => [n.id, n]))

  async function layOut(container: string | null): Promise<{ width: number; height: number }> {
    const items = childrenOf(model, container)
    const boxes: Box[] = []
    for (const id of items) {
      if (model.groups.has(id)) boxes.push({ id, ...(open.has(id) ? await layOut(id) : GROUP_BOX) })
      else {
        const node = byId.get(id)
        if (node) boxes.push({ id, ...sizeOf(node) })
      }
    }
    const links = new Map<string, { id: string; source: string; target: string }>()
    for (const edge of edges) {
      const source = directChild(model, container, edge.source)
      const target = directChild(model, container, edge.target)
      if (source && target && source !== target) links.set(`${source}->${target}`, { id: `l${links.size}`, source, target })
    }
    const positions = await place(boxes, [...links.values()])
    const minX = Math.min(...boxes.map((b) => positions[b.id]?.x ?? 0))
    const minY = Math.min(...boxes.map((b) => positions[b.id]?.y ?? 0))
    const dx = container ? FRAME_PAD - minX : 0
    const dy = container ? FRAME_HEADER + FRAME_PAD - minY : 0
    let width = 0
    let height = 0
    for (const box of boxes) {
      const at = positions[box.id] ?? { x: 0, y: 0 }
      result.positions[box.id] = { x: at.x + dx, y: at.y + dy }
      width = Math.max(width, at.x + dx + box.width)
      height = Math.max(height, at.y + dy + box.height)
    }
    const size = { width: width + FRAME_PAD, height: height + FRAME_PAD }
    if (container) result.frames[container] = size
    return size
  }

  await layOut(null)
  return result
}

/** Where an item is in flow coordinates, and its size: for fitting the view to it. */
export function absoluteBox(model: GroupModel, layout: GroupLayout, id: string, size: { width: number; height: number }) {
  let x = layout.positions[id]?.x ?? 0
  let y = layout.positions[id]?.y ?? 0
  for (let parent = model.parentOf.get(id); parent; parent = model.parentOf.get(parent)) {
    x += layout.positions[parent]?.x ?? 0
    y += layout.positions[parent]?.y ?? 0
  }
  return { x, y, ...(layout.frames[id] ?? size) }
}
