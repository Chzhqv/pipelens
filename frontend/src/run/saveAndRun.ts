/** What the Run form does. Saving first means a page reload can find the flow and replay. */
import { ApiError } from '../api/client'
import type { FlowError } from '../flow/types.gen'
import { saveFlow } from '../store/flowActions'
import { useFlowStore } from '../store/flowStore'
import { useRunStore } from './runStore'

/** Save, then start the run. A refused run (422) paints the bad nodes. */
export async function saveAndRun(inputs: Record<string, unknown>): Promise<void> {
  await saveFlow()
  try {
    await useRunStore.getState().start(useFlowStore.getState().toFlow(), inputs)
  } catch (error) {
    const errors = error instanceof ApiError ? (error.body as { errors?: FlowError[] })?.errors : undefined
    if (!errors) throw error
    useFlowStore.getState().setProblems(errors)
  }
}
