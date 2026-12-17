/** The React Flow canvas, wired to the flow store. */
import {
  Background,
  type Connection,
  Controls,
  type IsValidConnection,
  type NodeMouseHandler,
  type OnConnectEnd,
  ReactFlow,
  useNodesInitialized, useReactFlow,
  useViewportStore,
} from '@xyflow/react'
import '@xyflow/react/dist/base.css'
import { type DragEvent, useEffect, useMemo } from 'react'
import type { CanvasEdge, CanvasNode } from '../flow/convert'
import { PIPELINE_NODE_TYPES, type PipelineNodeType } from '../flow/model'
import { useToastStore } from '../notify/toastStore'
import { useRunStore } from '../run/runStore'
import { useFlowStore } from '../store/flowStore'
import { firstStopIn, outsideView } from '../tour/player'
import { prefersLessMotion } from '../tour/reducedMotion'
import { useTourStore } from '../tour/tourStore'
import { connectionProblem, refusalReason } from './connect'
import { styleEdges } from './edgeStyle'
import { edgeTypes } from './edgeTypes'
import { EmptyHint } from './EmptyHint'
import { GroupControls, GroupViewport } from './GroupNode'
import { groupNodeTypes } from './groupNodeTypes'
import { firstStopInGroup } from './groups'
import { useGroupStore } from './groupStore'
import { type GroupNodeData, useGroupView, useShownBox } from './useGroups'
import { nodeTypes } from './nodeTypes'
import { DRAG_TYPE } from './Palette'

const isValidConnection: IsValidConnection<CanvasEdge> = (connection) => {
  const { nodes, edges } = useFlowStore.getState()
  return connectionProblem(nodes, edges, connection) === null
}

const onConnect = (connection: Connection) => useFlowStore.getState().connect(connection)

/** When an edge is dropped on a port that refuses it, say why. */
const onConnectEnd: OnConnectEnd = (_event, { isValid, fromHandle, toHandle }) => {
  if (isValid !== false || !fromHandle || !toHandle) return
  const { nodes, edges } = useFlowStore.getState()
  const reason = refusalReason(nodes, edges, fromHandle, toHandle)
  if (reason) useToastStore.getState().show('info', reason)
}

/** Delete through the store, so one key press is one undo step. */
async function onBeforeDelete({ nodes, edges }: { nodes: CanvasNode[]; edges: CanvasEdge[] }) {
  useFlowStore.getState().remove(
    nodes.map((n) => n.id),
    edges.map((e) => e.id),
  )
  return false
}

/** Edges with a validation problem are painted red; edges that carried a value animate; a recorded run marks its arrows. */
function useStyledEdges(): CanvasEdge[] {
  const edges = useFlowStore((s) => s.edges)
  const problems = useFlowStore((s) => s.problems)
  const flowId = useFlowStore((s) => s.doc.id)
  const runNodes = useRunStore((s) => (s.flowId === flowId ? s.view.nodes : undefined))
  const place = useTourStore((s) => s.place)
  const overlay = useTourStore((s) => s.overlay)
  return useMemo(() => styleEdges(edges, problems, runNodes, place ?? undefined, overlay), [edges, problems, runNodes, place, overlay])
}

/** During a walkthrough, clicking a box jumps to the first stop in it, if there is one. */
const onNodeClick: NodeMouseHandler<CanvasNode> = (_event, node) => {
  const { tour, jump } = useTourStore.getState()
  if (!tour) return
  const group = node.type === 'groupBox' ? (node.data as unknown as GroupNodeData).group : null
  const index = group ? firstStopInGroup(tour.stops, group) : firstStopIn(tour, node.id)
  if (index >= 0) jump(index + 1)
}

/** With Follow on, move the view to the active box when it is not wholly visible. */
function TourFollow() {
  // In the group view, the box a stop's step is shown in (its group when that is collapsed).
  const active = useShownBox(useTourStore((s) => (s.follow ? s.place?.activeNode : undefined)))
  const shown = useGroupStore((s) => s.version)
  const at = useTourStore((s) => s.at)
  const width = useViewportStore((s) => s.width)
  const height = useViewportStore((s) => s.height)
  const { getInternalNode, getViewport, setCenter } = useReactFlow()
  // False while boxes a group has just shown are not measured yet: wait, their size is not known.
  const measured = useNodesInitialized()
  useEffect(() => {
    if (!active || !width || !height || !measured) return
    const node = getInternalNode(active)
    if (!node) return
    const { x, y } = node.internals.positionAbsolute
    const viewport = getViewport()
    const box = { x, y, width: node.measured.width ?? 0, height: node.measured.height ?? 0 }
    if (!outsideView(box, viewport, { width, height })) return
    void setCenter(x + box.width / 2, y + box.height / 2, { zoom: viewport.zoom, duration: prefersLessMotion() ? 0 : 400 })
    // `at`: check again on every stop, the user may have moved the view.
  }, [active, at, shown, measured, width, height, getInternalNode, getViewport, setCenter])
  return null
}

function useDropNode() {
  const { screenToFlowPosition } = useReactFlow()
  return (event: DragEvent) => {
    event.preventDefault()
    const type = event.dataTransfer.getData(DRAG_TYPE) as PipelineNodeType
    if (!PIPELINE_NODE_TYPES.includes(type)) return
    const position = screenToFlowPosition({ x: event.clientX, y: event.clientY })
    useFlowStore.getState().addNode(type, position)
  }
}

export function Canvas({ readOnly }: { readOnly: boolean }) {
  const nodes = useFlowStore((s) => s.nodes)
  const edges = useStyledEdges()
  const flowId = useFlowStore((s) => s.doc.id)
  const { onNodesChange, onEdgesChange, pushHistory } = useFlowStore.getState()
  const onDrop = useDropNode()
  const isMap = useFlowStore((s) => s.doc.meta?.mode === 'map')
  // Big maps: groups of files or folders instead of the steps themselves. Null for everything else.
  const grouped = useGroupView(flowId, nodes, edges, isMap)

  return (
    <div className="canvas" onDrop={readOnly ? undefined : onDrop} onDragOver={(e) => e.preventDefault()}>
      <ReactFlow
        key={flowId}
        nodes={grouped?.nodes ?? nodes}
        edges={grouped?.edges ?? edges}
        nodeTypes={grouped ? groupNodeTypes : nodeTypes}
        edgeTypes={edgeTypes}
        onNodeClick={onNodeClick}
        onNodesChange={grouped?.onNodesChange ?? onNodesChange}
        onEdgesChange={onEdgesChange}
        onNodeDragStart={grouped ? undefined : pushHistory}
        onSelectionDragStart={grouped ? undefined : pushHistory}
        onMoveStart={grouped?.onMoveStart}
        onMoveEnd={grouped?.onMoveEnd}
        onConnect={onConnect}
        onConnectEnd={onConnectEnd}
        isValidConnection={isValidConnection}
        onBeforeDelete={onBeforeDelete}
        nodesConnectable={!readOnly}
        deleteKeyCode={readOnly ? null : ['Backspace', 'Delete']}
        fitView
        fitViewOptions={{ maxZoom: 1 }}
        minZoom={0.1}
      >
        <Background />
        <Controls showInteractive={false}>{grouped && <GroupControls />}</Controls>
        <TourFollow />
        {grouped && <GroupViewport />}
      </ReactFlow>
      <EmptyHint />
    </div>
  )
}
