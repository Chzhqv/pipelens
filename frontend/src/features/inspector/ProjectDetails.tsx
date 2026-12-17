/** Shown when nothing is chosen: where to start reading. */
import type { Graph } from '../../model/graph'
import { plural } from '../../shared/format'
import { EditedParts } from './PartEdits'
import { FunctionRow, Section, ShortList } from './pieces'

/** What a call to a library is, in plain words. */
const OUTSIDE: Record<string, string> = { llm_call: 'model call', http_call: 'web request' }

export function ProjectDetails({ graph }: { graph: Graph }) {
  const { coverage, externals } = graph.raw.architecture
  const inCode = (f: number) => graph.parts[graph.partOf[f]]?.kind === 'code'
  const all = graph.functions.map((_, f) => f).filter(inCode)
  const entries = all.filter((f) => graph.functions[f].entry)
  const hubs = all.filter((f) => graph.degree[f] > 0).sort((a, b) => graph.degree[b] - graph.degree[a]).slice(0, 20)
  const known = coverage.calls_linked + coverage.calls_outside
  return (
    <>
      <header className="inspector-head">
        <h2>{graph.project}</h2>
        <p>{plural(graph.parts.filter((p) => p.kind === 'code').length, 'part')}, {plural(coverage.files, 'file')}, {plural(coverage.functions, 'function')}</p>
        <p className="inspector-text">{coverage.calls === 0 ? 'No calls were found in this code.' : coverage.calls_untraced === 0
            ? `All ${plural(coverage.calls, 'call')} found in the code are understood.`
            : `${Math.floor((known / Math.max(1, coverage.calls)) * 100)}% of the ${coverage.calls.toLocaleString('en')} calls are understood. The other ${coverage.calls_untraced.toLocaleString('en')} could not be traced by reading the code.`}</p>
      </header>
      <EditedParts graph={graph} />
      {entries.length > 0 && (
        <Section title="Where it starts" count={entries.length}>
          <ShortList items={entries}>{(f) => <FunctionRow key={f} graph={graph} index={f} detail={graph.files[graph.functions[f].file].path} />}</ShortList>
        </Section>
      )}
      {hubs.length > 0 && (
        <Section title="What most code goes through">
          <ShortList items={hubs}>{(f) => <FunctionRow key={f} graph={graph} index={f} detail={plural(graph.degree[f], 'connection')} />}</ShortList>
        </Section>
      )}
      {externals.length > 0 && (
        <Section title="What it talks to">
          <ul className="inspector-list">
            {externals.map((e) => <li key={`${e.library}${e.kind}`} className="inspector-row is-plain"><i className="dot is-hollow" /><span>{e.library}</span><small>{plural(e.count, OUTSIDE[e.kind] ?? 'call')}</small></li>)}
          </ul>
        </Section>
      )}
    </>
  )
}
