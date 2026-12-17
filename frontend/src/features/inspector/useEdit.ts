/** Saving the person's changes to the parts. */
import { useState } from 'react'
import type { Graph } from '../../model/graph'
import { useWorkspace } from '../../model/workspace'
import type { Architecture } from '../../shared/api/graph'

type Edit = Architecture['edits'][number]

/** Adds an edit; a newer name or description of the same part replaces the older one. */
export const withEdit = (edits: Edit[], edit: Edit): Edit[] => [
  ...edits.filter((e) => !((e.op === 'rename' || e.op === 'summary') && e.op === edit.op && e.part === edit.part)),
  edit,
]

export function useEdit(graph: Graph) {
  const edit = useWorkspace((s) => s.edit)
  const busy = useWorkspace((s) => s.saving)
  const [failed, setFailed] = useState(false)
  /** Resolves true when the change was saved. */
  const save = async (edits: Edit[]): Promise<boolean> => {
    setFailed(false)
    try {
      await edit(edits)
      return true
    } catch {
      setFailed(true)
      return false
    }
  }
  return { save, busy, failed, edits: graph.raw.architecture.edits }
}
