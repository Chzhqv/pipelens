/** "Make runnable": turn the selected map steps into a new, editable pipeline. */
import { useState } from 'react'
import { useShallow } from 'zustand/react/shallow'
import { makeRunnable } from '../api/imports'
import { openLoadedFlow, validateCurrent } from '../store/flowActions'
import { useFlowStore } from '../store/flowStore'
import { ENVIRONMENT_WARNING } from '../panels/warnings'

async function convert(importId: string, stepIds: string[]) {
  const flow = await makeRunnable(importId, stepIds)
  await openLoadedFlow(flow)
  await validateCurrent() // shows which inputs still need wiring
}

function ConfirmDialog(props: { project: string; onConfirm: () => void; onClose: () => void }) {
  return (
    <div className="overlay">
      <div role="dialog" aria-label="Make runnable" className="dialog">
        <h2>Make runnable</h2>
        <p className="warning">
          Running these steps will run code from {props.project} on your machine without a sandbox.
        </p>
        <p className="warning">{ENVIRONMENT_WARNING}</p>
        <p>A new flow is created. The map stays as it is.</p>
        <button type="button" onClick={props.onConfirm}>
          Create flow
        </button>
        <button type="button" onClick={props.onClose}>
          Cancel
        </button>
      </div>
    </div>
  )
}

interface Props {
  importId: string
  project: string
  run: (task: () => Promise<unknown>) => void
}

export function MakeRunnable({ importId, project, run }: Props) {
  const [asking, setAsking] = useState(false)
  const selected = useFlowStore(useShallow((s) => s.nodes.filter((n) => n.selected).map((n) => n.id)))

  const confirm = () => {
    setAsking(false)
    run(() => convert(importId, selected))
  }

  return (
    <>
      <button type="button" disabled={selected.length === 0} onClick={() => setAsking(true)}>
        Make runnable
      </button>
      <span className="hint">
        {selected.length === 0 ? 'Select steps first (Ctrl/⌘-click or Shift-drag for several).' : `${selected.length} selected`}
      </span>
      {asking && <ConfirmDialog project={project} onConfirm={confirm} onClose={() => setAsking(false)} />}
    </>
  )
}
