/** The project in numbers: what is large, what everything goes through, and which parts are tied together. */
import type { CSSProperties, ReactNode } from 'react'
import { useMemo } from 'react'
import type { Graph } from '../../model/graph'
import { useWorkspace } from '../../model/workspace'
import { plural } from '../../shared/format'
import { cssColor, partTint } from '../../shared/palette'
import { Matrix } from './Matrix'
import { lengthOf, partsBySize, topFunctions } from './measure'
import './overview.css'

const TOP = 12

interface BarRow {
  key: number
  part: number
  name: string
  value: number
  text: string
  title: string
  go: () => void
}

function Bars({ graph, rows, code = false }: { graph: Graph; rows: BarRow[]; code?: boolean }) {
  const most = Math.max(1, ...rows.map((r) => r.value))
  return (
    <ul className="bars">
      {rows.map((row) => (
        <li key={row.key}>
          <button type="button" title={row.title} onClick={row.go} style={{ '--tint': cssColor(partTint(row.part, graph.parts[row.part]?.kind ?? '')) } as CSSProperties}>
            <i className="dot" />
            <span className={code ? 'is-code' : undefined}>{row.name}</span>
            <span className="bar"><i style={{ width: `${(row.value / most) * 100}%` }} /></span>
            <b>{row.text}</b>
          </button>
        </li>
      ))}
    </ul>
  )
}

function Panel({ title, note, wide, children }: { title: string; note: ReactNode; wide?: boolean; children: ReactNode }) {
  return (
    <section className={wide ? 'is-wide' : undefined}>
      <h2>{title}</h2>
      <p>{note}</p>
      {children}
    </section>
  )
}

/** How much of the code's calls the map can vouch for. */
function Coverage({ graph }: { graph: Graph }) {
  const { calls, calls_linked, calls_outside, calls_untraced } = graph.raw.architecture.coverage
  const kinds = [
    { name: 'to a function of this project', count: calls_linked, look: 'is-linked' },
    { name: 'to a library or the language itself', count: calls_outside, look: 'is-outside' },
    { name: 'not traced: the target is only known when the program runs', count: calls_untraced, look: 'is-unknown' },
  ]
  return (
    <div className="coverage">
      <div className="coverage-bar" aria-hidden="true">{kinds.map((k) => k.count > 0 && <i key={k.look} className={k.look} style={{ flexGrow: k.count }} title={`${k.count.toLocaleString('en')} ${k.name}`} />)}</div>
      <ul>{kinds.map((k) => <li key={k.look}><i className={k.look} /><b>{k.count.toLocaleString('en')}</b> {k.name} <small>{((k.count / Math.max(1, calls)) * 100).toFixed(0)}%</small></li>)}</ul>
    </div>
  )
}

export default function OverviewView() {
  const graph = useWorkspace((s) => s.graph)!
  const look = useWorkspace((s) => s.look)
  const rows = useMemo(() => {
    const ofFunction = (value: (f: number) => number, text: (f: number) => string) =>
      topFunctions(graph, value, TOP).map((f): BarRow => ({
        key: f, part: graph.partOf[f], name: graph.functions[f].name, value: value(f), text: text(f), title: `${graph.files[graph.functions[f].file].path}:${graph.functions[f].line}`,
        go: () => look({ kind: 'function', index: f }),
      }))
    const callers = (f: number) => graph.incoming.start[f + 1] - graph.incoming.start[f]
    return {
      parts: partsBySize(graph).map((p): BarRow => ({
        key: p, part: p, name: graph.parts[p].name, value: graph.parts[p].counts.functions, text: graph.parts[p].counts.functions.toLocaleString('en'),
        title: plural(graph.parts[p].counts.files, 'file'), go: () => look({ kind: 'part', index: p }),
      })),
      used: ofFunction(callers, (f) => `${callers(f)}`),
      long: ofFunction((f) => lengthOf(graph, f), (f) => `${lengthOf(graph, f)}`),
    }
  }, [graph, look])
  const { coverage } = graph.raw.architecture
  return (
    <div className="overview">
      <Panel title="How much of the calls is understood" note={`${coverage.calls.toLocaleString('en')} calls are written in ${plural(coverage.files, 'file')}.`} wide><Coverage graph={graph} /></Panel>
      <Panel title="Calls between parts" note="Read a row: this part calls the parts in the columns. Parts are ordered so that calls go to the right of the line. Calls on the left of it go back, and tie two parts together." wide><Matrix graph={graph} /></Panel>
      <Panel title="Parts by size" note="Number of functions."><Bars graph={graph} rows={rows.parts} /></Panel>
      <Panel title="Used by the most functions" note="Number of functions that call it. A change here is felt in many places."><Bars graph={graph} rows={rows.used} code /></Panel>
      <Panel title="Longest functions" note="Number of lines."><Bars graph={graph} rows={rows.long} code /></Panel>
    </div>
  )
}
