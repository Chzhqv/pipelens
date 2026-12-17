/** Why two parts are joined: the lines of code that say so. */
import type { Graph } from '../../model/graph'
import { linkName } from '../../model/target'
import { useWorkspace } from '../../model/workspace'
import { plural } from '../../shared/format'
import { Section } from './pieces'

export function LinkDetails({ graph, index }: { graph: Graph; index: number }) {
  const look = useWorkspace((s) => s.look)
  const link = graph.partLinks[index]
  const shown = link.evidence.length
  return (
    <>
      <header className="inspector-head">
        <h2>{linkName(graph, index)}</h2>
        <p>{plural(link.calls, 'call')}, {plural(link.imports, 'import')}{link.confidence !== 'exact' && <b>{link.confidence}</b>}</p>
      </header>
      <Section title={link.calls > shown ? `Where, ${shown} of ${link.calls}` : 'Where'}>
        <ul className="inspector-evidence">
          {link.evidence.map((e, i) => {
            const caller = e.caller ? graph.functionById.get(e.caller) : undefined
            const callee = e.callee ? graph.functionById.get(e.callee) : undefined
            return (
              <li key={i}>
                <button type="button" disabled={caller === undefined} onClick={() => caller !== undefined && look({ kind: 'function', index: caller })}>
                  <span>{caller !== undefined && callee !== undefined ? <>{graph.functions[caller].name} <i>calls</i> {graph.functions[callee].name}</> : 'import'}</span>
                  <code>{e.text}</code>
                  <small>{e.file}:{e.line}</small>
                </button>
              </li>
            )
          })}
        </ul>
      </Section>
    </>
  )
}
