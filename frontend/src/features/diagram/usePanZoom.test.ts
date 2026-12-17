import { expect, it } from 'vitest'
import { inSight } from './usePanZoom'

const view = { x: 0, y: 0, width: 600, height: 400 }
const box = (x: number, y: number) => ({ x, y, width: 100, height: 60 })

it('leaves the view alone when everything is in it', () => {
  expect(inSight(view, [box(100, 100), box(300, 200)])).toBe(view)
  expect(inSight(view, [])).toBe(view)
})
it('moves only as far as it must, and keeps its size', () => {
  const moved = inSight(view, [box(700, 100)])
  expect(moved).toMatchObject({ y: 0, width: 600, height: 400 })
  expect(moved.x + moved.width).toBeGreaterThan(800)
  expect(moved.x).toBeLessThan(300)
})
it('steps back when the boxes are too far from each other for it', () => {
  const back = inSight(view, [box(0, 0), box(1100, 500)])
  expect(back.width / back.height).toBeCloseTo(1.5)
  expect(back.x).toBeLessThan(0)
  expect(back.x + back.width).toBeGreaterThan(1200)
  expect(back.y + back.height).toBeGreaterThan(560)
})
