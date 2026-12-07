/** The top bar: flow name, open/save, checks, layout, undo/redo, export. */
import { useEffect, useState } from 'react'
import { ImportDialog } from '../importer/ImportDialog'
import { getHealth } from '../api/client'
import { type FlowSummary, listFlows } from '../api/flows'
import { RunControls } from '../run/RunControls'
import { autoLayout, exportJson, newFlow, openFlow, saveFlow, validateCurrent } from '../store/flowActions'
import { useFlowStore } from '../store/flowStore'
import { TextInput } from './fields'

type BackendState = 'checking' | 'ok' | 'down'

function BackendStatus() {
  const [backend, setBackend] = useState<BackendState>('checking')
  useEffect(() => {
    getHealth()
      .then((h) => setBackend(h.status === 'ok' ? 'ok' : 'down'))
      .catch(() => setBackend('down'))
  }, [])
  return (
    <span data-testid="backend-status" className={`status status-${backend}`}>
      backend {backend}
    </span>
  )
}

/** The "Open" drop-down. The list is fetched again each time it gets focus. */
function OpenFlow({ run }: { run: (task: () => Promise<unknown>) => void }) {
  const [flows, setFlows] = useState<FlowSummary[]>([])
  const dirty = useFlowStore((s) => s.dirty)
  const refresh = () => run(async () => setFlows(await listFlows()))
  useEffect(() => {
    listFlows()
      .then(setFlows)
      .catch(() => setFlows([]))
  }, [])

  const open = (id: string) => {
    if (dirty && !window.confirm('Discard unsaved changes?')) return
    run(() => openFlow(id))
  }
  return (
    <select aria-label="Open flow" value="" onFocus={refresh} onChange={(e) => e.target.value && open(e.target.value)}>
      <option value="">Open…</option>
      {flows.map((f) => (
        <option key={f.id} value={f.id}>
          {f.name}
          {f.mode === 'map' ? ' (map)' : ''}
        </option>
      ))}
    </select>
  )
}

export function Toolbar({ run, notice }: { run: (task: () => Promise<unknown>) => void; notice: string }) {
  const name = useFlowStore((s) => s.doc.name)
  const dirty = useFlowStore((s) => s.dirty)
  const canUndo = useFlowStore((s) => s.past.length > 0)
  const canRedo = useFlowStore((s) => s.future.length > 0)
  const readOnly = useFlowStore((s) => s.doc.meta?.mode === 'map')
  const { rename, undo, redo } = useFlowStore.getState()
  const [importing, setImporting] = useState(false)

  const startNew = () => {
    if (!dirty || window.confirm('Discard unsaved changes?')) newFlow()
  }
  const startImport = () => {
    if (!dirty || window.confirm('Discard unsaved changes?')) setImporting(true)
  }
  const validate = () =>
    run(async () => {
      if (await validateCurrent()) window.alert('No problems found.')
    })

  const save = () =>
    run(async () => {
      await saveFlow()
      await validateCurrent() // paint problems, but a work in progress is still saved
    })

  return (
    <header className="toolbar">
      <strong>pipelens</strong>
      <TextInput label="Flow name" value={name} onCommit={rename} />
      <span className="dirty">{dirty ? 'unsaved changes' : ''}</span>
      <button type="button" onClick={startNew}>New</button>
      <OpenFlow run={run} />
      <button type="button" onClick={startImport}>Import</button>
      <button type="button" disabled={readOnly} onClick={save}>Save</button>
      <button type="button" disabled={readOnly} onClick={validate}>Validate</button>
      <RunControls run={run} />
      <button type="button" onClick={() => run(autoLayout)}>Auto layout</button>
      <button type="button" disabled={readOnly || !canUndo} onClick={undo}>Undo</button>
      <button type="button" disabled={readOnly || !canRedo} onClick={redo}>Redo</button>
      <button type="button" onClick={exportJson}>Export JSON</button>
      <span role="alert" className="notice">{notice}</span>
      <BackendStatus />
      {importing && <ImportDialog onClose={() => setImporting(false)} />}
    </header>
  )
}
