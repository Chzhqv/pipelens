/** The source lines behind the selected node, for maps and for flows made from them. */
import { useEffect, useState } from 'react'
import { getSource, type SourceLines } from '../../shared/api/imports'
import type { SourceRef } from '../../shared/api/types.gen'
import { reportError } from '../notify/report'
import { useFlowStore } from '../store/flowStore'
import { functionName } from '../tour/player'
import { useTourStore } from '../tour/tourStore'
import type { TourStop } from '../tour/types'

/** Extra lines shown before and after the referenced ones. */
const CONTEXT = 3

/** `focus`: one line marked more strongly than the rest, e.g. the calling line in a walkthrough. */
function Lines({ source, reference, focus }: { source: SourceLines; reference: SourceRef; focus?: number }) {
  return (
    <pre className="source">
      {source.lines.map((text, index) => {
        const number = source.start + index
        const marked = number >= reference.line && number <= reference.end_line
        const classes = ['source-line', marked && 'marked', number === focus && 'focus']
        return (
          <div key={number} className={classes.filter(Boolean).join(' ')}>
            <span className="line-number">{number}</span>
            {text}
          </div>
        )
      })}
    </pre>
  )
}

function Reference({ importId, reference, focus }: { importId: string; reference: SourceRef; focus?: number }) {
  const [source, setSource] = useState<SourceLines | null>(null)
  const [failed, setFailed] = useState(false)
  const { file, line, end_line } = reference

  useEffect(() => {
    let alive = true
    getSource(importId, file, Math.max(1, line - CONTEXT), end_line + CONTEXT).then(
      (result) => alive && setSource(result),
      (problem) => {
        if (!alive) return
        setFailed(true)
        reportError('Loading the source', problem)
      },
    )
    return () => {
      alive = false
    }
  }, [importId, file, line, end_line])

  return (
    <article>
      <h3>
        {file}:{line}–{end_line}
      </h3>
      {failed && <p className="error">Could not load these lines.</p>}
      {!failed && !source && <p className="loading">Loading source…</p>}
      {source && <Lines source={source} reference={reference} focus={focus} />}
    </article>
  )
}

/**
 * The code around a walkthrough stop: the map reference that holds the stop's line (in the
 * stop's box, the box we came from, or any box), else just a few lines around it.
 */
function stopReference(stop: TourStop, nodes: { id: string; data: { node: { source_refs?: SourceRef[] | null } } }[]): SourceRef {
  const holds = (ref: SourceRef) => ref.file === stop.file && ref.line <= stop.line && stop.line <= ref.end_line
  const refsOf = (id: string | null) => nodes.find((n) => n.id === id)?.data.node.source_refs ?? []
  const found =
    refsOf(stop.node_id).find(holds) ??
    refsOf(stop.from_node_id).find(holds) ??
    nodes.flatMap((n) => n.data.node.source_refs ?? []).find(holds)
  return found ?? { file: stop.file, line: stop.line, end_line: stop.line }
}

function TourSource({ importId, stop }: { importId: string; stop: TourStop }) {
  const nodes = useFlowStore((s) => s.nodes)
  const reference = stopReference(stop, nodes)
  return (
    <section aria-label="Source">
      <h2>Source: {functionName(stop.function)}</h2>
      <Reference key={`${reference.file}:${reference.line}`} importId={importId} reference={reference} focus={stop.line} />
    </section>
  )
}

export function SourcePanel() {
  const importId = useFlowStore((s) => s.doc.meta?.import_id)
  const stop = useTourStore((s) => (s.tour?.import_id === importId ? s.place?.stop : undefined))
  if (importId && stop) return <TourSource importId={importId} stop={stop} />
  return <SelectedSource />
}

function SelectedSource() {
  const importId = useFlowStore((s) => s.doc.meta?.import_id)
  const node = useFlowStore((s) => s.nodes.find((n) => n.selected)?.data.node)
  const refs = node?.source_refs ?? []
  if (!importId || refs.length === 0) return null
  return (
    <section aria-label="Source">
      <h2>Source: {node!.label}</h2>
      {refs.map((reference) => (
        <Reference key={`${node!.id}:${reference.file}:${reference.line}`} importId={importId} reference={reference} />
      ))}
    </section>
  )
}
