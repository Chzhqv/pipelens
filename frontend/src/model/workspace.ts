/** The open project: its graph, its layout, and what the person looks at. */
import { create } from 'zustand'
import { ApiError } from '../shared/api/client'
import { type Architecture, getGraph, putEdits } from '../shared/api/graph'
import { buildGraph, type Graph } from './graph'
import type { Layout } from './layout'
import { layoutOf } from './layoutClient'
import { findTarget, nameTarget } from './names'
import { PROJECT, sameTarget, type Target } from './target'

export type View = 'map' | 'diagram' | 'overview'
export const VIEWS: View[] = ['map', 'diagram', 'overview']

interface Workspace {
  importId: string | null
  status: 'empty' | 'loading' | 'ready' | 'failed'
  error: string | null
  graph: Graph | null
  layout: Layout | null
  /** Only the 3D map needs the layout: without it the other views still work. */
  layoutFailed: boolean
  target: Target
  view: View
  history: Target[]
  /** A change to the parts is on its way. The next one waits: it is made from the answer to this one. */
  saving: boolean
  open: (importId: string) => Promise<void>
  close: () => void
  look: (target: Target) => void
  back: () => void
  show: (view: View) => void
  /** Save the person's changes to the parts. They are kept on the server and survive a new import. */
  edit: (edits: Architecture['edits']) => Promise<void>
}

const CLOSED = { importId: null, status: 'empty', error: null, graph: null, layout: null, layoutFailed: false, target: PROJECT, history: [] } as const

function explain(error: unknown): string {
  if (!(error instanceof ApiError)) return error instanceof Error ? error.message : 'The project could not be opened.'
  const detail = (error.body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail
  return error.status === 0 ? 'The pipelens server does not answer. Is it running?' : `The server answered ${error.status}.`
}

export const useWorkspace = create<Workspace>((set, get) => ({
  ...CLOSED,
  history: [],
  view: 'map',
  saving: false,

  open: async (importId) => {
    set({ ...CLOSED, history: [], importId, status: 'loading' })
    const current = () => get().importId === importId // another project may have been opened meanwhile
    try {
      const graph = buildGraph(await getGraph(importId))
      if (!current()) return
      set({ graph, status: 'ready' })
      const layout = await layoutOf(graph).catch(() => null)
      if (current()) set({ layout, layoutFailed: layout === null })
    } catch (error) {
      if (current()) set({ status: 'failed', error: explain(error) })
    }
  },
  close: () => set({ ...CLOSED, history: [] }),
  look: (target) => {
    const { target: before, history } = get()
    if (!sameTarget(before, target)) set({ target, history: [...history.slice(-49), before] })
  },
  back: () => {
    const { history } = get()
    if (history.length) set({ target: history.at(-1)!, history: history.slice(0, -1) })
  },
  show: (view) => set({ view }),
  edit: async (edits) => {
    const { importId, saving } = get()
    if (!importId || saving) return
    set({ saving: true })
    try {
      await putEdits(importId, edits)
      const graph = buildGraph(await getGraph(importId))
      const layout = await layoutOf(graph).catch(() => null)
      const { importId: open, graph: before, target } = get() // the person may have gone elsewhere meanwhile
      if (open === importId && before) set({ graph, layout, layoutFailed: layout === null, history: [], target: findTarget(graph, nameTarget(before, target)) })
    } finally {
      set({ saving: false })
    }
  },
}))
