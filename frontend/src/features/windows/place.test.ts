import { describe, expect, it } from 'vitest'
import type { Rect, Spot } from '../../model/stage'
import { around, outline } from './excerpt'
import { placeWindows, stackWindows, shared, type Wanted } from './place'

const ball = (x: number, y: number, r = 60): Spot => ({ x, y, rx: r, ry: r })
const windowAt = (spot: Spot, was: Wanted['was'] = null): Wanted => ({ spot, width: 200, height: 120, was })
const stage = { width: 1000, height: 800 }
const balls = [ball(300, 300), ball(700, 300), ball(300, 600), ball(700, 600), ball(500, 450)]
const room = { ...stage, boxes: balls.map((spot) => ({ spot, weight: 1 })), taken: [{ x: 440, y: 750, width: 120, height: 30 }] }
const rects = (wanted: Wanted[], space = room): Rect[] => placeWindows(wanted, space).map(({ x, y }) => ({ x, y, width: 200, height: 120 }))

describe('places for windows', () => {
  it('keeps them on the stage, apart from each other, and off the buttons', () => {
    const placed = rects(balls.map((b) => windowAt(b)))
    placed.forEach((rect, i) => {
      expect(rect.x).toBeGreaterThanOrEqual(8)
      expect(rect.y).toBeGreaterThanOrEqual(8)
      expect(rect.x + rect.width).toBeLessThanOrEqual(992)
      expect(rect.y + rect.height).toBeLessThanOrEqual(792)
      for (const other of [...placed.slice(i + 1), ...room.taken]) expect(shared(rect, other)).toBe(0)
    })
  })
  it('puts a window beside its own ball, not over it', () => {
    const [rect] = rects([windowAt(balls[0])])
    expect(shared(rect, { x: 270, y: 270, width: 60, height: 60 })).toBe(0)
    const away = Math.hypot(Math.max(rect.x - 300, 0, 300 - rect.x - 200), Math.max(rect.y - 300, 0, 300 - rect.y - 120))
    expect(away).toBeLessThan(90)
  })
  it('gives the same places for the same input, and stays where it was when that is still good', () => {
    const wanted = balls.map((b) => windowAt(b))
    const first = placeWindows(wanted, room)
    expect(placeWindows(wanted, room)).toEqual(first)
    const moved = balls.map((b, i) => windowAt(ball(b.x + 6, b.y - 4), { x: first[i].x - b.x, y: first[i].y - b.y }))
    placeWindows(moved, room).forEach((place, i) => {
      expect(Math.hypot(place.x - first[i].x, place.y - first[i].y)).toBeLessThan(12)
    })
  })
  it('says so when there is no room', () => {
    const small = { width: 320, height: 200, boxes: [], taken: [] }
    const places = placeWindows([ball(100, 100, 20), ball(200, 100, 20), ball(160, 60, 20)].map((b) => windowAt(b)), small)
    expect(places.some((place) => place.crowded)).toBe(true)
  })
})

describe('the lines of code a window shows', () => {
  it('has the call in the middle and stays inside the function', () => {
    expect(around(20, 10, 40, 3)).toEqual([19, 20, 21])
    expect(around(10, 10, 40, 3)).toEqual([10, 11, 12])
    expect(around(40, 10, 40, 5)).toEqual([36, 37, 38, 39, 40])
    expect(around(11, 10, 11, 5)).toEqual([10, 11])
  })
  it('shows a short function whole, and of a long one its first line and its calls', () => {
    expect(outline([12], 10, 13, 8)).toEqual([10, 11, 12, 13])
    expect(outline([55, 30, 30, 41, 70, 20], 10, 90, 8)).toEqual([10, 20, 30, 41, 55, 70])
    expect(outline([80], 10, 90, 5)).toEqual([10, 11, 12, 13, 80])
  })
})

describe('a place beside the view', () => {
  const room = { x: 500, y: 40, width: 300, height: 250 }
  it('puts one below the other in order, and says which do not fit', () => {
    const places = stackWindows([{ width: 300, height: 100 }, { width: 300, height: 120 }, { width: 300, height: 60 }], room)
    expect(places.map(({ x, y, crowded }) => [x, y, crowded])).toEqual([[500, 40, false], [500, 154, false], [500, 288, true]])
  })
})

it('says when a window hides much of a ball that matters', () => {
  const ball = { x: 150, y: 100, rx: 40, ry: 40 }
  const other = { x: 60, y: 100, rx: 60, ry: 60 }
  const at = (weight: number) => placeWindows([{ spot: ball, width: 190, height: 180, was: null }], { width: 206, height: 196, boxes: [{ spot: ball, weight: 1 }, { spot: other, weight }], taken: [] })[0]
  expect(at(1).hides).toBe(true)
})
