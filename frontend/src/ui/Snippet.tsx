/** A few lines of code in a small space. Pieces of a line can be marked: a marked piece can be pressed. */
import { Fragment, useMemo } from 'react'
import { highlight, highlightAll } from './highlight'
import { type Mark, piecesOf } from './pieces'

interface Props {
  lines: string[]
  start: number
  language: string
  /** The lines to show, by number. */
  rows: number[]
  marks: Mark[]
  /** Characters that fit in the width. */
  columns?: number
}

const indentOf = (line: string) => (line.trim() ? line.length - line.trimStart().length : Infinity)

export function Snippet({ lines, start, language, rows, marks, columns = 44 }: Props) {
  // Only Python needs the lines before: a text in triple quotes goes over several.
  const tokens = useMemo(() => (language === 'python' ? highlightAll(lines, language) : null), [lines, language])
  const shown = rows.filter((row) => lines[row - start] !== undefined)
  const indent = Math.min(...shown.map((row) => indentOf(lines[row - start])))
  return (
    <ol className="snippet">
      {shown.map((row, i) => {
        const text = lines[row - start]
        const mine = marks.filter((m) => m.line === row)
        const least = Number.isFinite(indent) ? indent : 0
        // A call far to the right comes into view: the line starts later then.
        const main = mine.find((m) => m.look !== 'link') ?? mine[0]
        const cut = main && main.to - least > columns ? Math.min(main.from, main.to - columns + 2) : least
        return (
          <Fragment key={row}>
            {i > 0 && row > shown[i - 1] + 1 && <li className="snippet-gap" aria-hidden="true">⋯</li>}
            <li className={mine.some((m) => m.look !== 'link') ? 'is-marked' : undefined}>
              <span aria-hidden="true">{row}</span>
              <code>
                {cut > least && <i>…</i>}
                {piecesOf(tokens?.[row - start] ?? highlight(text, language), mine, cut).map(({ text: piece, kind, mark }, k) =>
                  mark ? (
                    <button key={k} type="button" className={`snippet-mark is-${mark.look}`} data-call={mark.id} aria-label={mark.name} title={mark.name} onClick={mark.onPress}>{piece}</button>
                  ) : kind ? <span key={k} className={kind}>{piece}</span> : piece,
                )}
              </code>
            </li>
          </Fragment>
        )
      })}
    </ol>
  )
}
