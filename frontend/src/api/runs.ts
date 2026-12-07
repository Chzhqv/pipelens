// Run endpoints (PLAN.md section 3.7). The event WebSocket is in run/socket.ts.
import type { Flow } from '../flow/types.gen'
import { sendJson } from './client'

export const startRun = (flow: Flow, inputs: Record<string, unknown>) =>
  sendJson<{ run_id: string }>('POST', '/runs', { flow, inputs })

export const cancelRun = (runId: string) => sendJson<unknown>('POST', `/runs/${encodeURIComponent(runId)}/cancel`)
