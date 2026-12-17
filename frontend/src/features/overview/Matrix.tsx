/** Who calls whom, as a table: a real one, so it can be read without seeing the shades. */
import { useMemo } from 'react'
import type { Graph } from '../../model/graph'
import { useWorkspace } from '../../model/workspace'
import { plural } from '../../shared/format'
import { callsBetween, orderParts } from './measure'

export function Matrix({ graph }: { graph: Graph }) {
  const look = useWorkspace((s) => s.look)
  const { order, calls, most } = useMemo(() => {
    const calls = callsBetween(graph)
    return { order: orderParts(graph), calls, most: Math.max(1, ...calls.flat()) }
  }, [graph])
  const linkOf = (a: number, b: number) => graph.partLinks.findIndex((l) => l.source === graph.parts[a].key && l.target === graph.parts[b].key)
  return (
    <div className="matrix">
      <table>
        <thead>
          <tr><td />{order.map((b) => <th key={b} scope="col"><span>{graph.parts[b].name}</span></th>)}</tr>
        </thead>
        <tbody>
          {order.map((a, row) => (
            <tr key={a}>
              <th scope="row"><button type="button" onClick={() => look({ kind: 'part', index: a })}>{graph.parts[a].name}</button></th>
              {order.map((b, column) => {
                const count = calls[a][b]
                if (a === b) return <td key={b} className="is-self" />
                if (!count) return <td key={b} />
                const strength = 0.07 + 0.43 * Math.sqrt(count / most)
                const name = `${graph.parts[a].name} calls ${graph.parts[b].name}: ${plural(count, 'call')}${column < row ? ', against the usual direction' : ''}`
                return (
                  <td key={b} className={column < row ? 'is-back' : undefined}>
                    <button type="button" style={{ backgroundColor: `rgb(150 178 214 / ${strength.toFixed(2)})` }} onClick={() => look({ kind: 'link', index: linkOf(a, b) })}
                      title={name} aria-label={name}>{count}</button>
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
