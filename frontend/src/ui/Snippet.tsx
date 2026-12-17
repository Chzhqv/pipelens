/** A few lines of code in a small space. Pieces of a line can be marked: a marked piece can be pressed. */
import { type CSSProperties, Fragment, useMemo } from 'react'
import { highlight, highlightAll } from './highlight'
import { type Mark, piecesOf } from './pieces'

interface Props {
  lines: string[]
  start: number
  language: string
  /** The lines to show, by number. */
  rows: number[]
  marks: Mark[]
}

const indentOf = (line: string) => (line.trim() ? line.length - line.trimStart().length : Infinity)

export function Snippet({ lines, start, language, rows, marks }: Props) {
  // Only Python needs the lines before: a text in triple quotes goes over several.
  const tokens = useMemo(() => (language === 'python' ? highlightAll(lines, language) : null), [lines, language])
  const shown = rows.filter((row) => lines[row - start] !== undefined)
  const least = Math.min(...shown.map((row) => indentOf(lines[row - start])))
  const cut = Number.isFinite(least) ? least : 0
  return (
    <ol className="snippet">
      {shown.map((row, i) => {
        const text = lines[row - start]
        const mine = marks.filter((m) => m.line === row)
        return (
          <Fragment key={row}>
            {i > 0 && row > shown[i - 1] + 1 && <li className="snippet-gap" aria-hidden="true">⋯</li>}
            <li data-row={row} className={mine.some((m) => m.look !== 'link') ? 'is-marked' : undefined}>
              <span aria-hidden="true">{row}</span>
              {/* A line that is too long goes on below, a little further in than it began. */}
              <code style={{ '--in': `${text.trim() ? indentOf(text) - cut + 2 : 0}ch` } as CSSProperties}>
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
