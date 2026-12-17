/** What the Run form does. Saving first means a page reload can find the flow and replay. */
import { saveFlow } from '../store/flowActions'
import { useFlowStore } from '../store/flowStore'
import { useRunStore } from './runStore'

export async function saveAndRun(inputs: Record<string, unknown>): Promise<void> {
  useRunStore.setState({ starting: true })
  try {
    await saveFlow()
    await useRunStore.getState().start(useFlowStore.getState().toFlow(), inputs)
  } finally {
    useRunStore.setState({ starting: false })
  }
}
