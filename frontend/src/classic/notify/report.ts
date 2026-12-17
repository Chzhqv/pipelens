/**
 * The one place failed actions end up. Every API call the user starts goes through
 * `attempt`, so failures always look the same: a toast with a readable message.
 * A list of flow problems (422) goes to the Problems panel instead.
 */
import { useBackendStore } from '../backend/backendStore'
import { useFlowStore } from '../store/flowStore'
import { describeError, flowErrors, isUnreachable } from './describeError'
import { useToastStore } from './toastStore'

export function reportError(action: string, error: unknown): void {
  const { show } = useToastStore.getState()
  const errors = flowErrors(error)
  if (errors) {
    useFlowStore.getState().setProblems(errors)
    show('error', `${action} was refused. See the Problems panel.`)
    return
  }
  if (isUnreachable(error)) useBackendStore.getState().markDown(describeError(error))
  show('error', `${action} failed: ${describeError(error)}`)
}

/** Run a task and report it if it fails. */
export function attempt(action: string, task: () => Promise<unknown>): Promise<void> {
  return task().then(
    () => undefined,
    (error) => reportError(action, error),
  )
}
