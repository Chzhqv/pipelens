/** Ask before closing or reloading the page while there are unsaved changes. */
import { useEffect } from 'react'
import { useFlowStore } from './store/flowStore'

function onBeforeUnload(event: BeforeUnloadEvent) {
  if (useFlowStore.getState().dirty) event.preventDefault()
}

export function useUnloadWarning() {
  useEffect(() => {
    window.addEventListener('beforeunload', onBeforeUnload)
    return () => window.removeEventListener('beforeunload', onBeforeUnload)
  }, [])
}
