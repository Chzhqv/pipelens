/** Sidebar section: what the run produced and its log. */
import { formatValue } from '../panels/values'
import { useFlowStore } from '../store/flowStore'
import { formatCost } from './format'
import { isRunning, useRunStore } from './runStore'

function Outputs({ outputs }: { outputs: Record<string, unknown> }) {
  const entries = Object.entries(outputs)
  if (entries.length === 0) return <p className="hint">No outputs.</p>
  return (
    <dl>
      {entries.map(([name, value]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd className="output-value">{formatValue(value)}</dd>
        </div>
      ))}
    </dl>
  )
}

function Log() {
  const log = useRunStore((s) => s.view.log)
  const nodes = useFlowStore((s) => s.nodes)
  const label = (id?: string) => (id ? `${nodes.find((n) => n.id === id)?.data.node.label ?? id}: ` : '')
  return (
    <ol className="run-log" aria-label="Run log">
      {log.map((line) => (
        <li key={line.seq}>
          {label(line.nodeId)}
          {line.message}
        </li>
      ))}
    </ol>
  )
}

export function RunPanel() {
  const flowId = useFlowStore((s) => s.doc.id)
  const shown = useRunStore((s) => s.flowId === flowId)
  const view = useRunStore((s) => s.view)
  const clear = useRunStore((s) => s.clear)
  const running = useRunStore(isRunning)
  if (!shown) return null

  const finished = view.status !== 'running'
  return (
    <section aria-label="Run" className="run-panel">
      <h2>Run</h2>
      {view.error && <p className="error">{`${view.error.kind}: ${view.error.message}`}</p>}
      {finished && (
        <>
          <h3>Outputs</h3>
          <Outputs outputs={view.outputs} />
          {view.costUsd > 0 && <p>Cost: {formatCost(view.costUsd)}</p>}
        </>
      )}
      <h3>Log</h3>
      <Log />
      <button type="button" disabled={running} onClick={clear}>
        Clear run
      </button>
    </section>
  )
}
