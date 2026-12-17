/** Building blocks of the inspector's pages. */
import { type CSSProperties, type ReactNode, useEffect, useState } from 'react'
import type { Graph } from '../../model/graph'
import { sourceLines } from '../../model/source'
import { useWorkspace } from '../../model/workspace'
import { cssColor, partTint } from '../../shared/palette'
import { Code } from '../../ui/Code'

const FIRST_ROWS = 8

export function Section({ title, count, children }: { title: string; count?: number; children: ReactNode }) {
  return (
    <section className="inspector-section">
      <h3>{title}{count !== undefined && <span>{count.toLocaleString('en')}</span>}</h3>
      {children}
    </section>
  )
}

/** A list that starts short: the rest is one click away. */
export function ShortList<T>({ items, children, first = FIRST_ROWS }: { items: T[]; first?: number; children: (item: T, index: number) => ReactNode }) {
  const [all, setAll] = useState(false)
  return (
    <>
      <ul className="inspector-list">{(all ? items : items.slice(0, first)).map(children)}</ul>
      {!all && items.length > first && <button type="button" className="inspector-more" onClick={() => setAll(true)}>Show {items.length - first} more</button>}
    </>
  )
}

/** A function that can be gone to. `sure` false: the link was worked out, not read. */
export function FunctionRow({ graph, index, detail, sure = true, calls = 1 }: { graph: Graph; index: number; detail?: string; sure?: boolean; calls?: number }) {
  const look = useWorkspace((s) => s.look)
  const f = graph.functions[index]
  const part = graph.partOf[index]
  return (
    <li>
      <button type="button" className="inspector-row" onClick={() => look({ kind: 'function', index })} title={`${graph.files[f.file].path}:${f.line}`}>
        <i className="dot" style={{ '--tint': cssColor(partTint(part, graph.parts[part]?.kind ?? '')) } as CSSProperties} />
        <span className="is-code">{f.name}</span>
        {!sure && <em title="Worked out from names and types, not certain">likely</em>}
        <small>{calls > 1 ? `${calls} calls` : detail}</small>
      </button>
    </li>
  )
}

/** Lines of a file, fetched when shown. */
export function SourceCode({ graph, file, start, end, marked }: { graph: Graph; file: number; start: number; end: number; marked?: number[] }) {
  const { path, language } = graph.files[file]
  const [lines, setLines] = useState<string[] | null>(null)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let wanted = true
    sourceLines(graph.importId, path, start, end).then((got) => wanted && setLines(got), () => wanted && setFailed(true))
    return () => {
      wanted = false
    }
  }, [graph, path, start, end])
  if (failed) return <p className="inspector-note">The code of this file can no longer be read.</p>
  if (!lines) return <div className="code" aria-busy="true" style={{ minHeight: Math.min(end - start + 1, 12) * 19 }} />
  return <Code lines={lines} start={start} language={language} marked={marked} label={`${path}, from line ${start}`} />
}
