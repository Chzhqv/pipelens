/** "Make runnable": turn the selected map steps into a new, editable pipeline. */
import { useState } from 'react'
import { useShallow } from 'zustand/react/shallow'
import { makeRunnable } from '../../shared/api/imports'
import { attempt } from '../notify/report'
import { openLoadedFlow, validateCurrent } from '../store/flowActions'
import { useFlowStore } from '../store/flowStore'
import { whyNotRunnable } from './languages'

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

export function MakeRunnable({ importId, project }: { importId: string; project: string }) {
  const [asking, setAsking] = useState(false)
  const [busy, setBusy] = useState(false)
  const selected = useFlowStore(useShallow((s) => s.nodes.filter((n) => n.selected).map((n) => n.id)))
  // The first reason a selected step cannot become runnable (a function of a language that cannot run here).
  const refused = useFlowStore((s) => {
    for (const n of s.nodes) if (n.selected) {
      const reason = whyNotRunnable(n.data.node)
      if (reason) return reason
    }
    return null
  })

  const confirm = () => {
    setAsking(false)
    setBusy(true)
    void attempt('Make runnable', () => convert(importId, selected)).finally(() => setBusy(false))
  }

  return (
    <>
      <button
        type="button"
        disabled={busy || selected.length === 0 || refused !== null}
        title={refused ?? undefined}
        onClick={() => setAsking(true)}
      >
        {busy ? 'Creating…' : 'Make runnable'}
      </button>
      <span className="hint">
        {refused ??
          (selected.length === 0 ? 'Select steps first (Ctrl/⌘-click or Shift-drag for several).' : `${selected.length} selected`)}
      </span>
      {asking && <ConfirmDialog project={project} onConfirm={confirm} onClose={() => setAsking(false)} />}
    </>
  )
}
