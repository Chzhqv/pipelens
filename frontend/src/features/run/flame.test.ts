import { expect, it } from 'vitest'
import type { Span } from '../../model/script'
import { momentIn, timeOf } from './flame'

const span = (start: number, end: number): Span => ({ node: 0, depth: 0, start, end, step: 0, us: null, failed: false })

it('a click on a long call goes to the moment under the mouse, not back to its start', () => {
  const time = timeOf(800, { from: 0, to: 10_000 }, 1000)
  expect(time).toBeCloseTo(8000)
  expect(momentIn(span(0, 10_000), time)).toBe(time)
})

it('a click beside a very short call still lands inside it', () => {
  expect(momentIn(span(500, 590), 480)).toBe(501)
  expect(momentIn(span(500, 590), 620)).toBe(589)
  expect(momentIn(span(500, 500.5), 480)).toBe(501)
})
