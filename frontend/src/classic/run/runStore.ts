/** The run being watched: its view (from the reducer), its connection, and start/stop. */
import { create } from 'zustand'
import { cancelRun, startRun } from '../../shared/api/runs'
import type { Flow, RunEvent } from '../../shared/api/types.gen'
import { emptyRun, type RunView, runReducer } from './reducer'
import { type Connection, type SocketOptions, watchRun } from './socket'

/** Remembered so a page reload can replay the run. */
export const LAST_RUN_KEY = 'pipelens.lastRun'

interface RunState {
  runId: string | null
  flowId: string | null
  connection: Connection
  view: RunView
  /** True from "Start" until the server has accepted the run. */
  starting: boolean
  /** Options for the socket; tests put a fake WebSocket here. */
  socketOptions: SocketOptions

  start: (flow: Flow, inputs: Record<string, unknown>) => Promise<void>
  attach: (runId: string, flowId: string) => void
  /** After a page load: follow the last run again, if it was for this flow. */
  resume: (flowId: string) => void
  /** After the connection was lost: follow the same run again, from the start. */
  reconnect: () => void
  cancel: () => Promise<void>
  receive: (event: RunEvent) => void
  clear: () => void
}

let stopWatching: (() => void) | undefined

export const useRunStore = create<RunState>()((set, get) => ({
  runId: null,
  flowId: null,
  connection: 'done',
  view: emptyRun,
  starting: false,
  socketOptions: {},

  start: async (flow, inputs) => {
    const { run_id } = await startRun(flow, inputs)
    get().attach(run_id, flow.id)
  },

  attach: (runId, flowId) => {
    stopWatching?.()
    set({ runId, flowId, view: { ...emptyRun, status: 'running' } })
    localStorage.setItem(LAST_RUN_KEY, JSON.stringify({ runId, flowId }))
    stopWatching = watchRun(
      runId,
      {
        lastSeq: () => get().view.lastSeq,
        onEvent: (event) => get().receive(event),
        onConnection: (connection) => {
          set({ connection })
          if (connection === 'no_such_run') get().clear()
        },
      },
      get().socketOptions,
    )
  },

  resume: (flowId) => {
    const saved = localStorage.getItem(LAST_RUN_KEY)
    if (!saved) return
    const last = JSON.parse(saved) as { runId: string; flowId: string }
    if (last.flowId === flowId && get().runId !== last.runId) get().attach(last.runId, flowId)
  },

  reconnect: () => {
    const { runId, flowId } = get()
    if (runId && flowId) get().attach(runId, flowId)
  },

  cancel: async () => {
    const { runId } = get()
    if (runId) await cancelRun(runId)
  },

  receive: (event) => set((state) => ({ view: runReducer(state.view, event) })),

  clear: () => {
    stopWatching?.()
    stopWatching = undefined
    localStorage.removeItem(LAST_RUN_KEY)
    set({ runId: null, flowId: null, connection: 'done', view: emptyRun })
  },
}))

/** A run we are still following. After "lost" the user may start over. */
export const isRunning = (state: { view: RunView; connection: Connection }) =>
  state.view.status === 'running' && state.connection !== 'lost'
