/** The top bar: flow name, open/save, checks, run, layout, undo/redo, export. */
import { useEffect, useState } from 'react'
import { type FlowSummary, listFlows } from '../../shared/api/flows'
import { useBackendStore } from '../backend/backendStore'
import { ExamplesMenu } from '../examples/ExamplesMenu'
import { attempt } from '../notify/report'
import { useToastStore } from '../notify/toastStore'
import { RunControls } from '../run/RunControls'
import { autoLayout, confirmDiscard, exportJson, newFlow, openFlow, saveFlow, validateCurrent } from '../store/flowActions'
import { useFlowStore } from '../store/flowStore'
import { useUiStore } from '../store/uiStore'
import { TextInput } from './fields'

function BackendStatus() {
  const status = useBackendStore((s) => s.status)
  return (
    <span data-testid="backend-status" className={`status status-${status}`}>
      backend {status}
    </span>
  )
}

/** The "Open" drop-down. The list is fetched again each time it gets focus. */
function OpenFlow() {
  const [flows, setFlows] = useState<FlowSummary[] | null>(null)
  const backendOk = useBackendStore((s) => s.status === 'ok')
  const load = async () => setFlows(await listFlows())

  useEffect(() => {
    // Quiet here: the backend banner already says when nothing answers.
    if (backendOk) listFlows().then(setFlows, () => undefined)
  }, [backendOk])

  const open = (id: string) => {
    if (id && confirmDiscard()) void attempt('Opening the flow', () => openFlow(id))
  }
  return (
    <select aria-label="Open flow" value="" onFocus={() => void attempt('Listing flows', load)} onChange={(e) => open(e.target.value)}>
      <option value="">Open…</option>
      {flows?.length === 0 && (
        <option value="" disabled>
          No saved flows yet
        </option>
      )}
      {flows?.map((f) => (
        <option key={f.id} value={f.id}>
          {f.name}
          {f.mode === 'map' ? ' (map)' : ''}
        </option>
      ))}
    </select>
  )
}

/** Save, then paint any problems. A work in progress is still saved. */
async function saveAndCheck() {
  await saveFlow()
  if (await validateCurrent()) useToastStore.getState().show('info', 'Saved.')
  else useToastStore.getState().show('info', 'Saved. Some things still need fixing: see Problems.')
}

async function validate() {
  if (await validateCurrent()) useToastStore.getState().show('info', 'No problems found.')
}

export function Toolbar() {
  const name = useFlowStore((s) => s.doc.name)
  const dirty = useFlowStore((s) => s.dirty)
  const empty = useFlowStore((s) => s.nodes.length === 0)
  const canUndo = useFlowStore((s) => s.past.length > 0)
  const canRedo = useFlowStore((s) => s.future.length > 0)
  const readOnly = useFlowStore((s) => s.doc.meta?.mode === 'map')
  const openImport = useUiStore((s) => s.openImport)
  const { rename, undo, redo } = useFlowStore.getState()

  return (
    <header className="toolbar">
      <strong>pipelens</strong>
      <TextInput label="Flow name" value={name} onCommit={rename} />
      <span className="dirty">{dirty ? 'unsaved changes' : ''}</span>
      <button type="button" onClick={() => confirmDiscard() && newFlow()}>New</button>
      <OpenFlow />
      <ExamplesMenu />
      <button type="button" onClick={() => confirmDiscard() && openImport()}>Import</button>
      <button type="button" disabled={readOnly} onClick={() => void attempt('Saving', saveAndCheck)}>Save</button>
      <button type="button" disabled={readOnly || empty} onClick={() => void attempt('Validating', validate)}>Validate</button>
      <RunControls />
      <button type="button" disabled={empty} onClick={() => void attempt('Auto layout', autoLayout)}>Auto layout</button>
      <button type="button" disabled={readOnly || !canUndo} onClick={undo}>Undo</button>
      <button type="button" disabled={readOnly || !canRedo} onClick={redo}>Redo</button>
      <button type="button" disabled={empty} onClick={exportJson}>Export JSON</button>
      <span className="spacer" />
      <BackendStatus />
    </header>
  )
}
