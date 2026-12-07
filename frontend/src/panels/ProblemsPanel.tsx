/** The validation problems from the last check. Click one to select its node. */
import { useFlowStore } from '../store/flowStore'

export function ProblemsPanel() {
  const problems = useFlowStore((s) => s.problems)
  const select = useFlowStore((s) => s.select)
  if (problems.length === 0) return null
  return (
    <section aria-label="Problems" className="problems">
      <h2>Problems ({problems.length})</h2>
      <ul>
        {problems.map((p, index) => (
          <li key={index}>
            <button type="button" onClick={() => p.node_id && select(p.node_id)}>
              {p.node_id ? `${p.node_id}: ` : ''}
              {p.message}
            </button>
          </li>
        ))}
      </ul>
    </section>
  )
}
