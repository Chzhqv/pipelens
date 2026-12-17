/**
 * What the screen needs to know about imports beyond the flow itself: where each project
 * came from, its warnings, and whether it had entry points.
 */
import { create } from 'zustand'
import { ApiError } from '../../shared/api/client'
import { getImport, type ImportView } from '../../shared/api/imports'
import { reportError } from '../notify/report'

interface ImportState {
  views: Record<string, ImportView>
  remember: (view: ImportView) => void
  /** Fetch an import we have not seen yet, e.g. after opening a saved map. */
  fetchMissing: (importId: string) => Promise<void>
}

export const useImportStore = create<ImportState>()((set, get) => ({
  views: {},
  remember: (view) => set((s) => ({ views: { ...s.views, [view.id]: view } })),
  fetchMissing: async (importId) => {
    if (get().views[importId]) return
    // The flow can still be read if the server no longer knows the import.
    await getImport(importId).then(get().remember, (error) => {
      if (!(error instanceof ApiError && error.status === 404)) reportError('Loading the import details', error)
    })
  },
}))

/** "…/support_bot" or "https://host/org/support_bot.git" → "support_bot". */
export function projectName(source: string): string {
  const last = source.replace(/\/+$/, '').split(/[/\\:]/).at(-1) ?? source
  return last.replace(/\.git$/, '') || source
}
