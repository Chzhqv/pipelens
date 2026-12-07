/** Run and Stop buttons plus the run status, shown in the toolbar. */
import { useState } from 'react'
import type { InputField } from '../flow/types.gen'
import { useFlowStore } from '../store/flowStore'
import { inputFields } from './inputs'
import { RunDialog } from './RunDialog'
import { isRunning, useRunStore } from './runStore'
import { saveAndRun } from './saveAndRun'

function statusText(status: string, connection: string): string {
  if (status === 'idle') return ''
  if (connection === 'lost') return 'Lost connection to the run'
  if (status === 'running') return connection === 'connecting' ? 'Running (connecting…)' : 'Running'
  return `Run ${status}`
}

export function RunControls({ run }: { run: (task: () => Promise<unknown>) => void }) {
  const [fields, setFields] = useState<InputField[] | null>(null)
  const flowId = useFlowStore((s) => s.doc.id)
  const isMap = useFlowStore((s) => s.doc.meta?.mode === 'map')
  const running = useRunStore(isRunning)
  const connection = useRunStore((s) => s.connection)
  const status = useRunStore((s) => (s.flowId === flowId ? s.view.status : 'idle'))

  const start = (values: Record<string, unknown>) => {
    setFields(null)
    run(() => saveAndRun(values))
  }

  if (isMap) return null
  return (
    <>
      <button type="button" disabled={running} onClick={() => setFields(inputFields(useFlowStore.getState().nodes))}>
        Run
      </button>
      <button type="button" disabled={!running} onClick={() => run(useRunStore.getState().cancel)}>
        Stop
      </button>
      <span data-testid="run-status" className={`run-status run-${status}`}>
        {statusText(status, connection)}
      </span>
      {fields && <RunDialog fields={fields} onRun={start} onClose={() => setFields(null)} />}
    </>
  )
}
