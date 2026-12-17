/** A clear "backend down" message with a retry button. */
import { useRunStore } from '../run/runStore'
import { reopenLastFlow } from '../store/flowActions'
import { useFlowStore } from '../store/flowStore'
import { attempt } from '../notify/report'
import { useToastStore } from '../notify/toastStore'
import { useBackendStore } from './backendStore'

const START_COMMAND = '.venv/bin/uvicorn pipelens.main:app --app-dir backend --host 127.0.0.1 --port 8000'

/** Once the backend answers again, pick up what could not be loaded before. */
async function retry() {
  if (!(await useBackendStore.getState().check())) return
  useToastStore.getState().clear()
  const { nodes, dirty, doc } = useFlowStore.getState()
  // Never replace something the user has started working on.
  if (nodes.length === 0 && !dirty) await attempt('Opening your last flow', reopenLastFlow)
  else useRunStore.getState().resume(doc.id)
}

export function BackendBanner() {
  const status = useBackendStore((s) => s.status)
  const reason = useBackendStore((s) => s.reason)
  if (status !== 'down') return null
  return (
    <div className="backend-down" role="alert">
      <strong>Backend down.</strong> <span>{reason}</span>
      <span>
        Start it from the project folder: <code>{START_COMMAND}</code>
      </span>
      <button type="button" onClick={() => void retry()}>
        Retry
      </button>
    </div>
  )
}
