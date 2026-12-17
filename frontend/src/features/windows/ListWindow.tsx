/** A window with the functions most code of a part goes through, and what each of them calls. */
import type { CSSProperties } from 'react'
import type { Graph } from '../../model/graph'
import { calledName, hubsOf, LIST_ROWS } from '../../model/hubs'
import { functionsIn, type Target, targetName } from '../../model/target'
import { plural } from '../../shared/format'

const MOST_CALLED = 6

interface Props {
  graph: Graph
  id: string
  box: number
  /** When there is too little room, the windows with the lowest rank go. */
  rank: number
  target: Target
  tint: string
  rows: number
  /** It stands inside its box: the box takes the clicks, the functions have their own. */
  docked: boolean
  dim: boolean
  look: (target: Target) => void
}

export function ListWindow({ graph, id, box, rank, target, tint, rows, docked, dim, look }: Props) {
  const name = targetName(graph, target)
  return (
    <div role="group" className={`window is-list${rows > LIST_ROWS ? ' is-large' : ''}${docked ? ' is-docked' : ''}${dim ? ' is-dim' : ''}`} data-window={id} data-box={box} data-rank={rank} data-docked={docked || undefined} style={{ '--tint': tint } as CSSProperties} aria-label={`${name}: what most code goes through`}>
      <header>
        <i className="dot" />
        {docked ? <span>{name}</span> : <button type="button" onClick={() => look(target)}>{name}</button>}
        <small title="The functions with the most connections">most used of {functionsIn(graph, target).length}</small>
      </header>
      <ul>
        {hubsOf(graph, target, rows).map(({ node, calls }) => (
          <li key={node}>
            {/* The explorer lists the same functions, so Tab goes from window to window and not through every row. */}
            <button type="button" tabIndex={-1} onClick={() => look({ kind: 'function', index: node })} title={`${graph.functions[node].name}: ${plural(graph.degree[node], 'connection')}`}>
              <span>{graph.functions[node].name}</span><small>{graph.degree[node]}</small>
            </button>
            {calls.length > 0 && <p title={`Calls ${calls.map((to) => graph.functions[to].name).join(', ')}`}>calls {calls.slice(0, MOST_CALLED).map((to) => calledName(graph, to)).join(', ')}</p>}
          </li>
        ))}
      </ul>
    </div>
  )
}
