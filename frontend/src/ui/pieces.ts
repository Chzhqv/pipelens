/** A line of code in pieces: by colour, and by what is marked in it. */
import type { Token } from './highlight'

export interface Mark {
  line: number
  from: number
  to: number
  /** How it looks: 'now' and 'next' for a run, 'chosen' for the way a person went, 'link' for the rest. */
  look: 'now' | 'next' | 'done' | 'chosen' | 'link'
  name: string
  /** Says that this is the call that leads on, for what draws a line from it. */
  id?: string
  onPress?: () => void
}

type Piece = { text: string; kind: Token[0]; mark: Mark | null }

/** Cuts the tokens of a line where marks begin and end, and leaves out the first `cut` characters. */
export function piecesOf(tokens: Token[], marks: Mark[], cut: number): Piece[] {
  const borders = new Set(marks.flatMap((m) => [m.from, m.to]).concat(cut))
  const pieces: Piece[] = []
  let at = 0
  for (const [kind, text] of tokens) {
    let begin = 0
    for (let i = 1; i <= text.length; i++) {
      if (i < text.length && !borders.has(at + i)) continue
      const from = at + begin
      const mark = marks.find((m) => m.from <= from && from < m.to) ?? null
      const last = pieces.at(-1)
      // A name such as #close is two tokens and one mark.
      if (mark && last?.mark === mark) last.text += text.slice(begin, i)
      else if (from >= cut) pieces.push({ text: text.slice(begin, i), kind, mark })
      begin = i
    }
    at += text.length
  }
  return pieces
}
