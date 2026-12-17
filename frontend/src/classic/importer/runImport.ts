/** Start an import, wait for it, and open the resulting map. */
import { createImport, getImport, type ImportRequest, type ImportStatus, type ImportView } from '../../shared/api/imports'
import { isUnreachable } from '../notify/describeError'
import { openLoadedFlow } from '../store/flowActions'
import { useImportStore } from './importStore'

const wait = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms))

export interface ImportOptions {
  onStatus: (status: ImportStatus) => void
  /** Aborted when the dialog is closed: stop asking, and do not open anything. */
  signal: AbortSignal
  pollMs?: number
}

/** Polls that may fail in a row (backend restarting) before we give up. */
const MAX_FAILURES = 3

async function poll(importId: string, options: ImportOptions): Promise<ImportView | null> {
  const { onStatus, signal, pollMs = 700 } = options
  let failures = 0
  while (!signal.aborted) {
    try {
      const view = await getImport(importId)
      if (signal.aborted) break
      failures = 0
      onStatus(view.status)
      if (view.status === 'done' || view.status === 'failed') return view
    } catch (error) {
      failures += 1
      if (!isUnreachable(error) || failures > MAX_FAILURES) throw error
    }
    await wait(pollMs)
  }
  return null
}

export async function runImport(request: ImportRequest, options: ImportOptions): Promise<void> {
  const { import_id } = await createImport(request)
  const view = await poll(import_id, options)
  if (!view) return
  if (view.status === 'failed' || !view.flow) throw new Error(view.error ?? 'The import failed.')
  useImportStore.getState().remember(view)
  await openLoadedFlow(view.flow, options.signal)
}
