/** Run and Stop buttons plus the run status, shown in the toolbar. */
import { useState } from 'react'
import type { InputField } from '../../shared/api/types.gen'
import { attempt } from '../notify/report'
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

export function RunControls() {
  const [fields, setFields] = useState<InputField[] | null>(null)
  const flowId = useFlowStore((s) => s.doc.id)
  const isMap = useFlowStore((s) => s.doc.meta?.mode === 'map')
  const running = useRunStore(isRunning)
  const starting = useRunStore((s) => s.starting)
  const empty = useFlowStore((s) => s.nodes.length === 0)
  const connection = useRunStore((s) => s.connection)
  const status = useRunStore((s) => (s.flowId === flowId ? s.view.status : 'idle'))

  const start = (values: Record<string, unknown>) => {
    setFields(null)
    void attempt('Starting the run', () => saveAndRun(values))
  }

  if (isMap) return null
  return (
    <>
      <button
        type="button"
        className="run-button"
        disabled={running || starting || empty}
        onClick={() => setFields(inputFields(useFlowStore.getState().nodes))}
      >
        {starting ? 'Starting…' : 'Run'}
      </button>
      <button type="button" disabled={!running} onClick={() => void attempt('Stopping the run', useRunStore.getState().cancel)}>
        Stop
      </button>
      <span data-testid="run-status" className={`run-status run-${status}`}>
        {statusText(status, connection)}
      </span>
      {fields && <RunDialog fields={fields} onRun={start} onClose={() => setFields(null)} />}
    </>
  )
}
