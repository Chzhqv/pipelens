/**
 * The state of the group view (zoom levels): which groups are open, the layout of what is shown,
 * and what the view should move to next. A view only: nothing here is saved, and the flow is
 * never changed or marked dirty by it.
 */
import { create } from 'zustand'
import type { GroupLayout } from './groupLayout'
import { allGroups, closeGroup, type GroupModel, openAround } from './groups'

/** What the viewport does once a new layout is shown. */
export type ViewFocus = { kind: 'fit' } | { kind: 'center'; id: string }

const NONE: ReadonlySet<string> = new Set()

interface GroupViewState {
  flowId: string | null
  model: GroupModel | null
  /** The open groups the layout belongs to: what is shown. */
  open: ReadonlySet<string>
  layout: GroupLayout | null
  /** The open groups asked for; shown once their layout is ready. */
  wanted: ReadonlySet<string>
  /** Applied with the next layout. */
  pendingFocus: ViewFocus | null
  /** Applied by the viewport after the layout with this version is shown. */
  focus: ViewFocus | null
  /** Goes up with every layout shown. */
  version: number
  /** Sizes React Flow measured, by box id. */
  measured: Record<string, { width: number; height: number }>
  /** Boxes the user dragged in this layout (view only). */
  moved: Record<string, { x: number; y: number }>
  /** Selected group boxes and frames (steps keep their selection in the flow store). */
  selected: ReadonlySet<string>

  reset: (flowId: string | null, model: GroupModel | null) => void
  request: (open: ReadonlySet<string>, focus: ViewFocus | null) => void
  show: (open: ReadonlySet<string>, layout: GroupLayout) => void
  expand: (id: string) => void
  collapse: (id: string) => void
  expandAll: () => void
  collapseAll: () => void
  /** Open the groups around a step (a walkthrough stop). */
  reveal: (stepId: string) => void
}

export const useGroupStore = create<GroupViewState>()((set, get) => ({
  flowId: null,
  model: null,
  open: NONE,
  layout: null,
  wanted: NONE,
  pendingFocus: null,
  focus: null,
  version: 0,
  measured: {},
  moved: {},
  selected: NONE,

  reset: (flowId, model) =>
    set({ flowId, model, open: NONE, layout: null, wanted: NONE, pendingFocus: { kind: 'fit' }, focus: null, measured: {}, moved: {}, selected: NONE }),
  request: (wanted, focus) => set({ wanted, pendingFocus: focus ?? get().pendingFocus }),
  show: (open, layout) => set((s) => ({ open, layout, focus: s.pendingFocus, pendingFocus: null, version: s.version + 1, moved: {} })),
  expand: (id) => {
    const { model, wanted, request } = get()
    if (model?.groups.has(id) && !wanted.has(id)) request(new Set([...wanted, id]), { kind: 'center', id })
  },
  collapse: (id) => {
    const { model, wanted, request } = get()
    if (model && wanted.has(id)) request(closeGroup(model, wanted, id), { kind: 'center', id })
  },
  expandAll: () => {
    const { model, request } = get()
    if (model) request(new Set(allGroups(model)), { kind: 'fit' })
  },
  collapseAll: () => get().request(NONE, { kind: 'fit' }),
  reveal: (stepId) => {
    const { model, wanted, request } = get()
    if (!model) return
    const next = openAround(model, wanted, stepId)
    if (next !== wanted) request(next, null)
  },
}))
