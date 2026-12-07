/** The part of a node that shows its live run state: streamed text, timing, error. */
import { useLayoutEffect, useRef } from 'react'
import type { NodeRun } from '../run/reducer'

/** Streamed text, always scrolled to the newest words. */
function Preview({ text }: { text: string }) {
  const box = useRef<HTMLPreElement>(null)
  useLayoutEffect(() => {
    if (box.current) box.current.scrollTop = box.current.scrollHeight
  }, [text])
  return (
    <pre ref={box} className="node-preview nowheel">
      {text}
    </pre>
  )
}

function summary(run: NodeRun): string {
  if (run.status === 'done') {
    const parts = [`${run.durationMs} ms`]
    if (run.tokens) parts.push(`${run.tokens} tokens`)
    if (run.costUsd) parts.push(`$${run.costUsd.toFixed(4)}`)
    return `done · ${parts.join(' · ')}`
  }
  if (run.status === 'skipped') return `skipped (${run.skipReason?.replaceAll('_', ' ')})`
  if (run.status === 'failed') return `failed: ${run.error?.message}`
  return run.status
}

export function RunBadge({ run }: { run: NodeRun }) {
  return (
    <div className="node-run">
      {run.text && <Preview text={run.text} />}
      <div className="node-run-summary">{summary(run)}</div>
    </div>
  )
}
