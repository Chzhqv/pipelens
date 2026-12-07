/** Things the toolbar does that need the server or take time: save, open, validate, layout, export. */
import { ApiError } from '../api/client'
import { createFlow, getFlow, updateFlow, validateFlow } from '../api/flows'
import { flowToCanvas } from '../flow/convert'
import type { Flow } from '../flow/types.gen'
import { layoutPositions } from '../layout/elk'
import { useFlowStore } from './flowStore'

/** Remembered in the browser so a page reload opens the same flow again. */
export const LAST_FLOW_KEY = 'pipelens.lastFlow'

/** A short text for an error banner. */
export function errorText(error: unknown): string {
  if (error instanceof ApiError && error.body) return `${error.message}: ${JSON.stringify(error.body).slice(0, 300)}`
  return error instanceof Error ? error.message : String(error)
}

export async function saveFlow(): Promise<void> {
  const store = useFlowStore.getState()
  const flow = store.toFlow()
  await (store.onServer ? updateFlow(flow) : createFlow(flow))
  // The user may have switched flows while we were waiting.
  if (useFlowStore.getState().doc.id === flow.id) useFlowStore.getState().markSaved()
  localStorage.setItem(LAST_FLOW_KEY, flow.id)
}

/** An imported map only has rough positions, so lay it out before showing it. */
async function laidOut(flow: Flow): Promise<Flow> {
  if (flow.meta?.mode !== 'map') return flow
  const canvas = flowToCanvas(flow)
  const positions = await layoutPositions(canvas.nodes, canvas.edges)
  return { ...flow, nodes: flow.nodes.map((n) => ({ ...n, position: positions[n.id] ?? n.position })) }
}

/** Show a flow the server already has, and remember it for the next page load. */
export async function openLoadedFlow(flow: Flow): Promise<void> {
  useFlowStore.getState().load(await laidOut(flow), true)
  localStorage.setItem(LAST_FLOW_KEY, flow.id)
}

export async function openFlow(id: string): Promise<void> {
  await openLoadedFlow(await getFlow(id))
}

/** On page load: open the flow used last, if the server still has it. */
export async function reopenLastFlow(): Promise<void> {
  const id = localStorage.getItem(LAST_FLOW_KEY)
  if (!id) return
  try {
    await openFlow(id)
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 404)) throw error
    localStorage.removeItem(LAST_FLOW_KEY)
  }
}

export function newFlow(): void {
  useFlowStore.getState().newFlow()
  localStorage.removeItem(LAST_FLOW_KEY)
}

/** Ask the backend to check the flow; the canvas paints the bad nodes. Returns true if fine. */
export async function validateCurrent(): Promise<boolean> {
  const result = await validateFlow(useFlowStore.getState().toFlow())
  useFlowStore.getState().setProblems(result.errors)
  return result.ok
}

export async function autoLayout(): Promise<void> {
  const { nodes, edges } = useFlowStore.getState()
  const positions = await layoutPositions(nodes, edges)
  useFlowStore.getState().moveNodes(positions)
}

export function exportJson(): void {
  const flow = useFlowStore.getState().toFlow()
  const url = URL.createObjectURL(new Blob([JSON.stringify(flow, null, 2)], { type: 'application/json' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `${flow.id}.json`
  link.click()
  URL.revokeObjectURL(url)
}
