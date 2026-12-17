/** Lines of code with their numbers. Marked lines are the ones a question is about: a call, a step of a run. */
import { useEffect, useMemo, useRef } from 'react'
import { highlightAll } from './highlight'

interface Props {
  lines: string[]
  start: number
  language: string
  marked?: number[]
  label: string
}

const NONE: number[] = []

export function Code({ lines, start, language, marked = NONE, label }: Props) {
  const tokens = useMemo(() => highlightAll(lines, language), [lines, language])
  const box = useRef<HTMLDivElement>(null)
  const first = marked[0]
  useEffect(() => {
    const line = first === undefined ? null : box.current?.querySelector<HTMLElement>(`[data-line="${first}"]`)
    if (line) box.current!.scrollTop = Math.max(0, line.offsetTop - box.current!.clientHeight / 2)
  }, [first, tokens])
  return (
    <div className="code" ref={box} role="region" aria-label={label} tabIndex={0}>
      <ol>
        {tokens.map((line, i) => (
          <li key={i} data-line={start + i} className={marked.includes(start + i) ? 'is-marked' : undefined}>
            <span aria-hidden="true">{start + i}</span>
            <code>{line.map(([kind, text], k) => (kind ? <span key={k} className={kind}>{text}</span> : text))}</code>
          </li>
        ))}
      </ol>
    </div>
  )
}
