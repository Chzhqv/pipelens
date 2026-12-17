/** Open one of the example flows as a new, unsaved copy. */
import { getExample } from '../../shared/api/examples'
import { LAST_FLOW_KEY, laidOut } from '../store/flowActions'
import { newFlowId, useFlowStore } from '../store/flowStore'

export async function openExample(name: string): Promise<void> {
  const flow = await getExample(name)
  const isMap = flow.meta?.mode === 'map'
  const copy = {
    ...flow,
    id: newFlowId(),
    // An example map has no real import behind it: no source to show, nothing to make runnable.
    meta: { ...flow.meta, import_id: null },
  }
  useFlowStore.getState().load(await laidOut(copy), false)
  // A pipeline copy only exists in the browser until it is saved.
  if (!isMap) useFlowStore.setState({ dirty: true })
  localStorage.removeItem(LAST_FLOW_KEY)
}
