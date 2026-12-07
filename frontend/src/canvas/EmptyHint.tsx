/** What an empty canvas says, so a first-time user knows where to start. */
import { ExamplesMenu } from '../examples/ExamplesMenu'
import { useFlowStore } from '../store/flowStore'
import { confirmDiscard } from '../store/flowActions'
import { useUiStore } from '../store/uiStore'

export const EMPTY_CANVAS_TEXT = 'Drag a node from the left, or Import a Python project'

export function EmptyHint() {
  const empty = useFlowStore((s) => s.nodes.length === 0)
  const openImport = useUiStore((s) => s.openImport)
  if (!empty) return null
  return (
    <div className="empty-hint" data-testid="empty-hint">
      <p>{EMPTY_CANVAS_TEXT}</p>
      <div>
        <button type="button" onClick={() => confirmDiscard() && openImport()}>
          Import a Python project
        </button>
        <ExamplesMenu />
      </div>
    </div>
  )
}
