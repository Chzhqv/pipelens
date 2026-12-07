// Flow endpoints (PLAN.md section 3.7).
import type { Flow, FlowError } from '../flow/types.gen'
import { getJson, sendJson } from './client'

export interface FlowSummary {
  id: string
  name: string
  mode: 'pipeline' | 'map'
  updated_at: string | number
}

export interface ValidationResult {
  ok: boolean
  errors: FlowError[]
}

const flowPath = (id: string) => `/flows/${encodeURIComponent(id)}`

export const listFlows = () => getJson<FlowSummary[]>('/flows')
export const getFlow = (id: string) => getJson<Flow>(flowPath(id))
export const createFlow = (flow: Flow) => sendJson<Flow>('POST', '/flows', flow)
export const updateFlow = (flow: Flow) => sendJson<Flow>('PUT', flowPath(flow.id), flow)
export const validateFlow = (flow: Flow) => sendJson<ValidationResult>('POST', '/flows/validate', flow)
