import { expect, it } from 'vitest'
import { leadDown, leadOver, tether } from './lines'

const rect = (x: number, y: number) => ({ x, y, width: 200, height: 100 })
const numbers = (path: string) => [...path.matchAll(/-?\d+(\.\d+)?/g)].map(([n]) => Number(n))

it('ties a window to the rim of its ball, and not when they touch', () => {
  // The window ends at x = 200, the ball begins at 350.
  expect(numbers(tether(rect(0, 0), { x: 400, y: 50, rx: 50, ry: 50 }))).toEqual([200, 50, 152, 0])
  expect(tether(rect(0, 0), { x: 230, y: 50, rx: 50, ry: 50 })).toBe('')
})
it('leaves a window on the side of the next one, and arrives at its near side', () => {
  const right = numbers(leadOver({ x: 80, y: 40 }, { x: 320, y: 60 }, rect(0, 0), rect(300, 0), [rect(0, 0), rect(300, 0)], 1000))
  expect([right[2], right.at(-2)]).toEqual([200, 300])
  const left = numbers(leadOver({ x: 380, y: 40 }, { x: 20, y: 60 }, rect(300, 0), rect(0, 0), [rect(0, 0), rect(300, 0)], 1000))
  expect([left[2], left.at(-2)]).toEqual([300, 200])
})
it('goes around the side with room when one window is above the other', () => {
  const free = numbers(leadOver({ x: 80, y: 40 }, { x: 40, y: 260 }, rect(20, 0), rect(0, 200), [rect(20, 0), rect(0, 200)], 1000))
  expect([free[2], free.at(-2)]).toEqual([220, 200])
  const atTheEdge = numbers(leadOver({ x: 880, y: 40 }, { x: 840, y: 260 }, rect(790, 0), rect(760, 200), [rect(790, 0), rect(760, 200)], 1000))
  expect([atTheEdge[2], atTheEdge.at(-2)]).toEqual([790, 760])
})
it('goes straight over when the windows overlap only a little, at different heights', () => {
  const path = numbers(leadOver({ x: 80, y: 340 }, { x: 200, y: 60 }, rect(0, 300), rect(180, 0), [rect(0, 300), rect(180, 0)], 1000))
  expect([path[2], path.at(-2)]).toEqual([200, 180])
})
it('goes around a third window and not over its code', () => {
  const [own, other, third] = [rect(400, 0), rect(400, 400), { x: 100, y: 120, width: 290, height: 260 }]
  const path = numbers(leadOver({ x: 480, y: 40 }, { x: 420, y: 420 }, own, other, [own, other, third], 1000))
  expect([path[2], path.at(-2)]).toEqual([600, 600])
})
it('goes down the free margin inside one window', () => {
  const path = numbers(leadDown({ x: 120, y: 60 }, { x: 24, y: 100 }))
  expect(Math.min(...path.filter((n) => n >= 0))).toBeLessThanOrEqual(10)
  expect(path.at(-1)).toBe(20)
})
