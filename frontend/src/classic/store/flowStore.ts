/**
 * The flow being edited: canvas nodes and edges, undo/redo, the dirty flag and the
 * last validation problems. Every real edit goes through `edit`, which records history.
 */
import type { EdgeChangeset, NodeChangeset } from '@xyflow/react'
import { create } from 'zustand'
import { connectionProblem, type ConnectionEnds } from '../canvas/connect'
import { type Canvas, type CanvasEdge, type CanvasNode, canvasToFlow, flowToCanvas, toCanvasEdge, toCanvasNode } from '../flow/convert'
import type { FlowDoc, FlowNode, PipelineNodeType } from '../flow/model'
import { newNode, nextId } from '../flow/newNode'
import { withDerivedPorts } from '../flow/ports'
import type { Flow, FlowError } from '../../shared/api/types.gen'

const HISTORY_LIMIT = 100

/** What a node edit may change. */
export type NodePatch = Partial<Pick<FlowNode, 'label' | 'notes' | 'inputs' | 'outputs'>> & {
  settings?: FlowNode['settings']
}

interface FlowState extends Canvas {
  past: Canvas[]
  future: Canvas[]
  dirty: boolean
  /** True once the server has this flow, so Save uses PUT instead of POST. */
  onServer: boolean
  problems: FlowError[]

  load: (flow: Flow, onServer: boolean) => void
  newFlow: () => void
  toFlow: () => Flow
  markSaved: () => void
  setProblems: (problems: FlowError[]) => void

  addNode: (type: PipelineNodeType, position: { x: number; y: number }) => string
  updateNode: (id: string, patch: NodePatch) => void
  connect: (ends: ConnectionEnds) => void
  remove: (nodeIds: string[], edgeIds: string[]) => void
  moveNodes: (positions: Record<string, { x: number; y: number }>) => void
  rename: (name: string) => void
  select: (nodeId: string | null) => void

  pushHistory: () => void
  undo: () => void
  redo: () => void
  onNodesChange: (changes: NodeChangeset<CanvasNode>) => void
  onEdgesChange: (changes: EdgeChangeset<CanvasEdge>) => void
}

export const newFlowId = () => `flow_${Math.random().toString(36).slice(2, 10)}`

export function blankFlow(): Flow {
  return {
    schema_version: 1,
    id: newFlowId(),
    name: 'Untitled flow',
    description: '',
    meta: { mode: 'pipeline', origin: 'builder', best_guess: false },
    nodes: [],
    edges: [],
  }
}

const snapshot = ({ doc, nodes, edges }: Canvas): Canvas => ({ doc, nodes, edges })

/** Imported maps: you may look and move things around, never change them. */
export const isMap = (state: { doc: FlowDoc }) => state.doc.meta?.mode === 'map'

/** Drop edges whose port no longer exists, e.g. after a template variable was removed. */
function pruneEdges(node: FlowNode, edges: CanvasEdge[]): CanvasEdge[] {
  const has = (ports: FlowNode['inputs'], name?: string | null) => ports?.some((p) => p.name === name) ?? false
  return edges.filter(
    (e) =>
      (e.source !== node.id || has(node.outputs, e.sourceHandle)) &&
      (e.target !== node.id || has(node.inputs, e.targetHandle)),
  )
}

export const useFlowStore = create<FlowState>()((set, get) => {
  /** Apply a change that can be undone. */
  function edit(change: Partial<Canvas>) {
    get().pushHistory()
    set({ ...change, dirty: !isMap(get()), problems: [] })
  }

  /** Move one step through history: from `from` onto the current state, saving it to `to`. */
  function travel(from: 'past' | 'future', to: 'past' | 'future') {
    const state = get()
    const next = state[from].at(-1)
    if (!next) return
    set({ ...next, [from]: state[from].slice(0, -1), [to]: [...state[to], snapshot(state)], dirty: true, problems: [] })
  }

  return {
    ...flowToCanvas(blankFlow()),
    past: [],
    future: [],
    dirty: false,
    onServer: false,
    problems: [],

    load: (flow, onServer) =>
      set({ ...flowToCanvas(flow), past: [], future: [], dirty: false, onServer, problems: [] }),
    newFlow: () => get().load(blankFlow(), false),
    toFlow: () => canvasToFlow(get()),
    markSaved: () => set({ dirty: false, onServer: true }),
    setProblems: (problems) => set({ problems }),

    addNode: (type, position) => {
      if (isMap(get())) return ''
      const { nodes } = get()
      const id = nextId(type, nodes.map((n) => n.id))
      const added = { ...toCanvasNode(newNode(type, id, position)), selected: true }
      edit({ nodes: [...nodes.map((n) => ({ ...n, selected: false })), added] })
      return id
    },

    updateNode: (id, patch) => {
      const { nodes, edges } = get()
      const current = nodes.find((n) => n.id === id)
      if (!current || isMap(get())) return
      const node = withDerivedPorts({ ...current.data.node, ...patch } as FlowNode)
      if (JSON.stringify(node) === JSON.stringify(current.data.node)) return
      edit({
        nodes: nodes.map((n) => (n.id === id ? { ...n, data: { node } } : n)),
        edges: pruneEdges(node, edges),
      })
    },

    connect: (ends) => {
      const { nodes, edges } = get()
      if (isMap(get()) || connectionProblem(nodes, edges, ends)) return
      const id = nextId('e', edges.map((e) => e.id))
      const { source, sourceHandle, target, targetHandle } = ends
      edit({ edges: [...edges, toCanvasEdge({ id, kind: 'data', source, sourceHandle, target, targetHandle })] })
    },

    remove: (nodeIds, edgeIds) => {
      if (isMap(get()) || (nodeIds.length === 0 && edgeIds.length === 0)) return
      const { nodes, edges } = get()
      const gone = new Set(nodeIds)
      edit({
        nodes: nodes.filter((n) => !gone.has(n.id)),
        edges: edges.filter((e) => !edgeIds.includes(e.id) && !gone.has(e.source) && !gone.has(e.target)),
      })
    },

    moveNodes: (positions) =>
      edit({ nodes: get().nodes.map((n) => (positions[n.id] ? { ...n, position: positions[n.id] } : n)) }),

    rename: (name) => {
      const doc: FlowDoc = { ...get().doc, name }
      if (!isMap(get()) && name && name !== get().doc.name) edit({ doc })
    },

    select: (nodeId) => set({ nodes: get().nodes.map((n) => ({ ...n, selected: n.id === nodeId })) }),

    pushHistory: () =>
      set((state) => ({ past: [...state.past, snapshot(state)].slice(-HISTORY_LIMIT), future: [] })),
    undo: () => travel('past', 'future'),
    redo: () => travel('future', 'past'),

    // React Flow reports selection, size and drag changes here. Deletes go through `remove`.
    onNodesChange: (changes) => {
      const moved = changes.getByType('position').some((c) => c.dragging)
      set((state) => ({ nodes: changes.applyTo(state.nodes), dirty: state.dirty || (moved && !isMap(state)) }))
    },
    onEdgesChange: (changes) => set((state) => ({ edges: changes.applyTo(state.edges) })),
  }
})
