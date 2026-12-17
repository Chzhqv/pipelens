/**
 * The group view of a big map (zoom levels): what React Flow gets instead of the flow's own nodes
 * and edges when a map has more than STEP_LIMIT steps. Small maps and pipelines get null, so
 * nothing changes for them.
 */
import { type NodeChange, NodeChangeset, type OnMove, type OnMoveStart, useViewportStore } from '@xyflow/react'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { CanvasEdge, CanvasNode } from '../flow/convert'
import { useFlowStore } from '../store/flowStore'
import { useTourStore } from '../tour/tourStore'
import { groupEdges } from './groupEdges'
import { GROUP_BOX, layoutGroups } from './groupLayout'
import { buildGroups, fileOf, type Group, groupToOpenOnZoom, isGroupId, ownerOf, visibleItems } from './groups'
import { useGroupStore } from './groupStore'

/** What a group box or frame node carries. */
export interface GroupNodeData {
  group: Group
  /** The map has more than one language: boxes name theirs. */
  showLanguages: boolean
  [key: string]: unknown
}

export interface GroupView {
  nodes: CanvasNode[]
  edges: CanvasEdge[]
  onNodesChange: (changes: NodeChangeset<CanvasNode>) => void
  onMoveStart: OnMoveStart
  onMoveEnd: OnMove
}

/** The map's groups, rebuilt only when its steps or their files change (not on selection). */
function useModel(nodes: CanvasNode[], isMap: boolean) {
  const key = isMap ? nodes.map((n) => `${n.id}|${fileOf(n)}`).join('\n') : ''
  const [memo, setMemo] = useState<{ key: string; model: ReturnType<typeof buildGroups> }>({ key: '', model: null })
  if (memo.key === key) return memo.model
  // Kept from render to render; rebuilt (during this render) only when the key changes.
  const next = { key, model: key ? buildGroups(nodes) : null }
  setMemo(next)
  return next.model
}

/** Lay out what is asked for, and show it when ready (the newest request wins). */
function useLayout(flowId: string, model: ReturnType<typeof useModel>) {
  const wanted = useGroupStore((s) => s.wanted)
  const storeModel = useGroupStore((s) => s.model)
  const storeFlow = useGroupStore((s) => s.flowId)
  const request = useRef(0)

  useEffect(() => {
    if (storeFlow !== flowId || storeModel !== model) useGroupStore.getState().reset(flowId, model)
  }, [flowId, model, storeFlow, storeModel])

  useEffect(() => {
    if (!model || storeModel !== model) return
    const mine = ++request.current
    const { nodes, edges } = useFlowStore.getState()
    const measured = useGroupStore.getState().measured
    const sized = nodes.map((n) => (measured[n.id] ? { ...n, measured: measured[n.id] } : n))
    void layoutGroups(model, wanted, sized, edges).then((layout) => {
      if (mine === request.current && useGroupStore.getState().model === model) useGroupStore.getState().show(wanted, layout)
    })
  }, [model, storeModel, wanted])
}

/** A walkthrough stop inside a collapsed group opens that group first. */
function useRevealStop(model: ReturnType<typeof useModel>) {
  const active = useTourStore((s) => s.place?.activeNode)
  const at = useTourStore((s) => s.at)
  const ready = useGroupStore((s) => s.model === model && model !== null)
  useEffect(() => {
    if (ready && active) useGroupStore.getState().reveal(active)
  }, [ready, active, at])
}

function viewNodes(nodes: CanvasNode[]): CanvasNode[] {
  const { model, open, layout, measured, moved, selected } = useGroupStore.getState()
  if (!model || !layout) return []
  const byId = new Map(nodes.map((n) => [n.id, n]))
  const { boxes, frames } = visibleItems(model, open)
  const shown = new Set([...boxes, ...frames])
  const showLanguages = model.languages.length > 1
  const result: CanvasNode[] = []
  const at = (id: string) => moved[id] ?? layout.positions[id] ?? { x: 0, y: 0 }
  // Parents before children, as React Flow wants: visibleItems lists them in that order.
  for (const id of [...shown].sort((a, b) => depth(a) - depth(b))) {
    const parent = model.parentOf.get(id)
    const inside = parent ? { parentId: parent } : {}
    const group = model.groups.get(id)
    if (group) {
      const frame = open.has(id)
      const size = frame ? layout.frames[id] : GROUP_BOX
      result.push({
        id,
        type: frame ? 'groupFrame' : 'groupBox',
        position: at(id),
        ...inside,
        // A style, not width/height: React Flow measures the box as for every other node.
        style: frame && size ? { width: size.width, height: size.height } : undefined,
        ...(measured[id] ? { measured: measured[id] } : {}),
        selected: selected.has(id),
        selectable: !frame,
        data: { group, showLanguages } as unknown as CanvasNode['data'],
        ...(frame ? { zIndex: -1 } : {}),
      })
    } else {
      const node = byId.get(id)
      if (node) result.push({ ...node, position: at(id), ...inside, ...(measured[id] ? { measured: measured[id] } : {}) })
    }
  }
  return result

  function depth(id: string) {
    let d = 0
    for (let p = model!.parentOf.get(id); p; p = model!.parentOf.get(p)) d++
    return d
  }
}

/** Selection of steps goes to the flow store (Make runnable and the source panel read it); the rest stays in the view. */
function onNodesChange(changes: NodeChangeset<CanvasNode>) {
  const forward: NodeChange<CanvasNode>[] = []
  const state = useGroupStore.getState()
  const measured = { ...state.measured }
  const moved = { ...state.moved }
  const selected = new Set(state.selected)
  for (const change of changes) {
    if (change.type === 'select') {
      if (isGroupId(change.id)) {
        if (change.selected) selected.add(change.id)
        else selected.delete(change.id)
      } else forward.push(change)
    } else if (change.type === 'dimensions' && change.dimensions) measured[change.id] = change.dimensions
    else if (change.type === 'position' && change.position) moved[change.id] = change.position
  }
  useGroupStore.setState({ measured, moved, selected })
  if (forward.length > 0) useFlowStore.getState().onNodesChange(new NodeChangeset<CanvasNode>(forward))
}

/** Zooming in on a collapsed group opens it; zooming out never closes one. */
function useZoomToOpen() {
  const width = useViewportStore((s) => s.width)
  const height = useViewportStore((s) => s.height)
  const start = useRef(1)
  const onMoveStart: OnMoveStart = (_event, viewport) => {
    start.current = viewport.zoom
  }
  const onMoveEnd: OnMove = (event, viewport) => {
    // Only the user's own zooming: moves made by the app (fit, follow) have no event.
    if (!event || viewport.zoom <= start.current + 1e-6) return
    const { model, open, layout } = useGroupStore.getState()
    if (!model || !layout) return
    let focus = { x: width / 2, y: height / 2 }
    const pointer = event as Partial<MouseEvent>
    const pane = (event.target as Element | null)?.closest?.('.react-flow')?.getBoundingClientRect()
    if (pane && typeof pointer.clientX === 'number' && typeof pointer.clientY === 'number') {
      focus = { x: pointer.clientX - pane.left, y: pointer.clientY - pane.top }
    }
    const boxes = visibleItems(model, open)
      .boxes.filter((id) => model.groups.has(id))
      .map((id) => ({ id, ...absolute(id) }))
    const target = groupToOpenOnZoom(boxes, viewport, { width, height }, focus)
    if (target) useGroupStore.getState().expand(target)

    function absolute(id: string) {
      let { x, y } = layout!.positions[id] ?? { x: 0, y: 0 }
      for (let p = model!.parentOf.get(id); p; p = model!.parentOf.get(p)) {
        x += layout!.positions[p]?.x ?? 0
        y += layout!.positions[p]?.y ?? 0
      }
      return { x, y, ...GROUP_BOX }
    }
  }
  return { onMoveStart, onMoveEnd }
}

export function useGroupView(flowId: string, nodes: CanvasNode[], styledEdges: CanvasEdge[], isMap: boolean): GroupView | null {
  const model = useModel(nodes, isMap)
  useLayout(flowId, model)
  useRevealStop(model)
  const zoom = useZoomToOpen()
  const ready = useGroupStore((s) => s.model === model && model !== null)
  // Any of these changes what is drawn.
  const open = useGroupStore((s) => s.open)
  const layout = useGroupStore((s) => s.layout)
  const measured = useGroupStore((s) => s.measured)
  const moved = useGroupStore((s) => s.moved)
  const selected = useGroupStore((s) => s.selected)
  const place = useTourStore((s) => s.place)
  const overlay = useTourStore((s) => s.overlay)

  const viewed = useMemo(
    () => (ready ? viewNodes(nodes) : []),
    // oxlint-disable-next-line react-hooks/exhaustive-deps -- viewNodes reads these from the group store
    [ready, nodes, open, layout, measured, moved, selected],
  )
  const edges = useMemo(() => {
    if (!ready || !model) return []
    return groupEdges(styledEdges, (id) => ownerOf(model, open, id), place ?? undefined, overlay)
  }, [ready, model, open, styledEdges, place, overlay])

  if (!model) return null
  return { nodes: viewed, edges, onNodesChange, ...zoom }
}

/** The box a step is shown in: itself, or its outermost collapsed group (for Follow). */
export function useShownBox(id: string | undefined): string | undefined {
  return useGroupStore((s) => (id && s.model ? ownerOf(s.model, s.open, id) : id))
}
