/** The source lines behind the selected node, for maps and for flows made from them. */
import { useEffect, useState } from 'react'
import { getSource, type SourceLines } from '../api/imports'
import type { SourceRef } from '../flow/types.gen'
import { errorText } from '../store/flowActions'
import { useFlowStore } from '../store/flowStore'

/** Extra lines shown before and after the referenced ones. */
const CONTEXT = 3

function Lines({ source, reference }: { source: SourceLines; reference: SourceRef }) {
  return (
    <pre className="source">
      {source.lines.map((text, index) => {
        const number = source.start + index
        const marked = number >= reference.line && number <= reference.end_line
        return (
          <div key={number} className={marked ? 'source-line marked' : 'source-line'}>
            <span className="line-number">{number}</span>
            {text}
          </div>
        )
      })}
    </pre>
  )
}

function Reference({ importId, reference }: { importId: string; reference: SourceRef }) {
  const [source, setSource] = useState<SourceLines | null>(null)
  const [error, setError] = useState('')
  const { file, line, end_line } = reference

  useEffect(() => {
    let alive = true
    getSource(importId, file, Math.max(1, line - CONTEXT), end_line + CONTEXT).then(
      (result) => alive && setSource(result),
      (problem) => alive && setError(errorText(problem)),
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
      {error && <p className="error">{error}</p>}
      {source && <Lines source={source} reference={reference} />}
    </article>
  )
}

export function SourcePanel() {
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
