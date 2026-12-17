import { expect, it } from 'vitest'
import { highlight } from './highlight'
import { type Mark, piecesOf } from './pieces'

const mark = (from: number, to: number): Mark => ({ line: 1, from, to, look: 'link', name: '' })
const text = (line: string, marks: Mark[], cut = 0) => piecesOf(highlight(line, 'typescript'), marks, cut).map((p) => (p.mark ? `[${p.text}]` : p.text)).join('')

it('cuts a line where a mark begins and ends, and leaves the rest as it was', () => {
  expect(text('const a = open(x)', [mark(10, 14)])).toBe('const a = [open](x)')
  expect(text('say(`log ${describe(e)}`)', [mark(11, 19)])).toBe('say(`log ${[describe](e)}`)')
})
it('keeps a name of two tokens in one mark', () => {
  expect(piecesOf(highlight('this.#close()', 'typescript'), [mark(5, 11)], 0).filter((p) => p.mark)).toHaveLength(1)
})
it('leaves out the start of a long line', () => {
  expect(text('        return send(x)', [mark(15, 19)], 8)).toBe('return [send](x)')
  expect(text('"a long text", open(x)', [mark(15, 19)], 12)).toBe('", [open](x)')
})
