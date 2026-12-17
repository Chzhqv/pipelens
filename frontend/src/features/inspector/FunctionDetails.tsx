import { type Graph, linksOf } from '../../model/graph'
import { useRun } from '../../model/run'
import { plural } from '../../shared/format'
import { Button } from '../../ui/Button'
import { FunctionRow, Section, ShortList, SourceCode } from './pieces'

const KINDS = { function: 'Function', method: 'Method', module: 'Code outside functions' }

export function FunctionDetails({ graph, index }: { graph: Graph; index: number }) {
  const f = graph.functions[index]
  const start = useRun((s) => s.starts.find((one) => one.function === f.id))
  const tasks = start?.tasks ?? []
  const { trace } = useRun.getState()
  const { links } = graph
  const outgoing = [...linksOf(graph.outgoing, index)]
  const incoming = [...linksOf(graph.incoming, index)]
  const outside = graph.externals.filter((e) => e.function === index)
  return (
    <>
      <header className="inspector-head">
        <h2 className="is-code">{f.name}</h2>
        <p>{KINDS[f.kind]}, {graph.files[f.file].path}:{f.line}{f.entry && <b>entry point</b>}</p>
        {f.doc && <p className="inspector-text">{f.doc}</p>}
      </header>
      {start && outgoing.length > 0 && <div className="inspector-acts"><Button look="solid" icon="trace" onClick={() => void trace(f.id, f.name)}>Trace from here</Button></div>}
      {tasks.length > 0 && (
        <Section title="Tasks" count={tasks.length}>
          <ShortList items={tasks}>
            {(task) => (
              <li key={task.id}>
                <button type="button" className="inspector-row" title={`Trace ${task.label}`} onClick={() => void trace(f.id, `${f.name} › ${task.label}`, task.id)}>
                  <i className="dot is-hollow" /><span className="is-code">{task.label}</span><small>{task.function === f.id ? `line ${task.line}` : 'trace'}</small>
                </button>
              </li>
            )}
          </ShortList>
        </Section>
      )}
      {incoming.length > 0 && (
        <Section title="Called by" count={incoming.length}>
          <ShortList items={incoming}>
            {(link) => <FunctionRow key={link} graph={graph} index={links.from[link]} calls={links.calls[link]} sure={links.confidence[link] === 0} detail={`line ${links.line[link]}`} />}
          </ShortList>
        </Section>
      )}
      {outgoing.length + outside.length > 0 && (
        <Section title="Calls" count={outgoing.length + outside.length}>
          <ShortList items={outgoing}>
            {(link) => <FunctionRow key={link} graph={graph} index={links.to[link]} calls={links.calls[link]} sure={links.confidence[link] === 0} detail={`line ${links.line[link]}`} />}
          </ShortList>
          {outside.length > 0 && (
            <ul className="inspector-list">
              {outside.map((e, i) => (
                <li key={i} className="inspector-row is-plain"><i className="dot is-hollow" /><span className="is-code">{e.api || e.library}</span><small>{e.kind === 'llm_call' ? 'language model' : 'web request'}, line {e.line}</small></li>
              ))}
            </ul>
          )}
        </Section>
      )}
      {incoming.length + outgoing.length + outside.length === 0 && <p className="inspector-note">No calls were found to or from this function.</p>}
      <Section title="Code">
        <SourceCode graph={graph} file={f.file} start={f.line} end={Math.max(f.line, f.end_line)} marked={f.kind === 'module' ? outgoing.slice(0, 1).map((l) => links.line[l]) : undefined} />
        <p className="inspector-note">{plural(Math.max(1, f.end_line - f.line + 1), 'line')}</p>
      </Section>
    </>
  )
}
