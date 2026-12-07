/**
 * Turns run events into what the screen shows (PLAN.md section 3.3).
 *
 * Events are applied strictly in `seq` order: 1, 2, 3... A duplicate or older event is
 * ignored. An event that jumps ahead is ignored too: the socket client notices and
 * reconnects with `?after_seq=`, so nothing in between gets lost.
 */
import type { ErrorInfo, RunEvent, RunFinished } from '../flow/types.gen'

export type NodeStatus = 'idle' | 'running' | 'done' | 'failed' | 'skipped'

export interface NodeRun {
  status: NodeStatus
  /** Tokens streamed so far. */
  text: string
  outputs?: Record<string, unknown>
  error?: ErrorInfo
  skipReason?: string
  durationMs?: number
  tokens?: number | null
  costUsd?: number | null
}

export interface LogLine {
  seq: number
  nodeId?: string
  message: string
}

export interface RunView {
  status: 'idle' | 'running' | RunFinished['status']
  lastSeq: number
  nodes: Record<string, NodeRun>
  log: LogLine[]
  outputs: Record<string, unknown>
  error?: ErrorInfo | null
  costUsd: number
}

export const emptyRun: RunView = { status: 'idle', lastSeq: 0, nodes: {}, log: [], outputs: {}, costUsd: 0 }

export const idleNode: NodeRun = { status: 'idle', text: '' }

function withNode(view: RunView, id: string, change: (node: NodeRun) => Partial<NodeRun>): RunView {
  const node = view.nodes[id] ?? idleNode
  return { ...view, nodes: { ...view.nodes, [id]: { ...node, ...change(node) } } }
}

function withLog(view: RunView, event: RunEvent, message: string): RunView {
  const nodeId = 'node_id' in event ? event.node_id : undefined
  return { ...view, log: [...view.log, { seq: event.seq, nodeId, message }] }
}

function apply(view: RunView, event: RunEvent): RunView {
  switch (event.type) {
    case 'run_started':
      return withLog({ ...view, status: 'running' }, event, 'Run started')
    case 'node_started':
      return withLog(withNode(view, event.node_id, () => ({ status: 'running' })), event, 'started')
    case 'node_log':
      return withLog(view, event, event.message)
    case 'node_token': // not logged: there are very many of these
      return withNode(view, event.node_id, (node) => ({ text: node.text + event.text }))
    case 'node_finished': {
      const next = withNode(view, event.node_id, () => ({
        status: 'done',
        outputs: event.outputs_preview,
        durationMs: event.duration_ms,
        tokens: event.tokens,
        costUsd: event.cost_usd,
      }))
      return withLog(next, event, `finished in ${event.duration_ms} ms`)
    }
    case 'node_skipped': {
      const next = withNode(view, event.node_id, () => ({ status: 'skipped', skipReason: event.reason }))
      return withLog(next, event, `skipped (${event.reason.replaceAll('_', ' ')})`)
    }
    case 'node_failed': {
      const next = withNode(view, event.node_id, () => ({ status: 'failed', error: event.error }))
      return withLog(next, event, `failed: ${event.error.message}`)
    }
    case 'run_finished': {
      const next: RunView = {
        ...view,
        status: event.status,
        outputs: event.outputs ?? {},
        error: event.error,
        costUsd: event.cost_usd ?? 0,
      }
      return withLog(next, event, `Run ${event.status}`)
    }
  }
}

export function runReducer(view: RunView, event: RunEvent): RunView {
  if (event.seq !== view.lastSeq + 1) return view
  return { ...apply(view, event), lastSeq: event.seq }
}
