import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { describe, expect, it } from 'vitest'
import {
  back,
  badges,
  breadcrumb,
  firstStopIn,
  functionName,
  isLast,
  jump,
  next,
  outsideView,
  placeAt,
  stopMs,
} from './player'
import type { Tour } from './types'

/** The backend's snapshot: support_bot from `main`, one box per function. */
const tour = JSON.parse(readFileSync(resolve(import.meta.dirname, '../../../../backend/tests/importer/support_bot.tour.json'), 'utf8')) as Tour
const last = tour.stops.length - 1

describe('moving through a tour', () => {
  it('next and back stop at both ends', () => {
    expect(next(tour, 0)).toBe(1)
    expect(next(tour, last)).toBe(last)
    expect(back(tour, 1)).toBe(0)
    expect(back(tour, 0)).toBe(0)
    expect(isLast(tour, last)).toBe(true)
    expect(isLast(tour, 0)).toBe(false)
  })

  it('jump takes a stop number and stays inside the tour', () => {
    expect(jump(tour, 1)).toBe(0)
    expect(jump(tour, 12)).toBe(11)
    expect(jump(tour, 0)).toBe(0)
    expect(jump(tour, 999)).toBe(last)
  })

  it('an empty tour stays at 0', () => {
    const empty: Tour = { ...tour, stops: [] }
    expect(next(empty, 0)).toBe(0)
    expect(jump(empty, 5)).toBe(0)
    expect(placeAt(empty, 0)).toBeNull()
  })

  it('times stops: 1.2 s for a call, 0.5 s for a return, scaled by speed', () => {
    const [enter, , , external] = tour.stops
    const ret = tour.stops.find((s) => s.kind === 'return')!
    expect(stopMs(enter, 1)).toBe(1200)
    expect(stopMs(external, 1)).toBe(1200)
    expect(stopMs(ret, 1)).toBe(500)
    expect(stopMs(enter, 2)).toBe(600)
    expect(stopMs(ret, 0.5)).toBe(1000)
  })

  it('finds the first stop in a box', () => {
    expect(firstStopIn(tour, 's_5')).toBe(0) // main
    expect(firstStopIn(tour, 's_8')).toBe(7) // route
    expect(firstStopIn(tour, 's_nowhere')).toBe(-1)
  })
})

describe('active and visited', () => {
  it('stop 1 has an active box and nothing visited', () => {
    const place = placeAt(tour, 0)!
    expect(place.activeNode).toBe('s_5')
    expect(place.activeEdge).toBeNull()
    expect([...place.visitedNodes]).toEqual([])
    expect([...place.visitedEdges]).toEqual([])
  })

  it('a call travels its edge forwards, a return backwards', () => {
    expect(placeAt(tour, 2)).toMatchObject({ activeNode: 's_2', activeEdge: 'c_3', backwards: false })
    expect(placeAt(tour, 6)).toMatchObject({ activeNode: 's_4', activeEdge: 'c_3', backwards: true })
  })

  it('visited holds earlier boxes and edges, without the active ones', () => {
    const place = placeAt(tour, 7)! // handle_ticket calls route (c2)
    expect(place.activeNode).toBe('s_8')
    expect([...place.visitedNodes].sort()).toEqual(['s_2', 's_3', 's_4', 's_5'])
    expect([...place.visitedEdges]).toEqual(['c_5', 'c_3', 'c_2'])
    const back = placeAt(tour, 6)! // back in handle_ticket over c_3
    expect([...back.visitedNodes]).toEqual(['s_5', 's_2', 's_3'])
    expect([...back.visitedEdges]).toEqual(['c_5', 'c_2'])
  })

  it('an external call stays in its box, with no edge', () => {
    expect(placeAt(tour, 3)).toMatchObject({ activeNode: 's_2', activeEdge: null })
  })

  it('a call inside one box has no edge', () => {
    const shared: Tour = { ...tour, stops: tour.stops.map((s) => (s.n === 2 ? { ...s, node_id: 's_5', edge_id: null } : s)) }
    expect(placeAt(shared, 1)).toMatchObject({ activeNode: 's_5', activeEdge: null })
  })
})

describe('words', () => {
  it('names functions and builds the call stack', () => {
    expect(functionName('fn:support_bot.main.handle_ticket')).toBe('handle_ticket')
    expect(breadcrumb(tour, 0)).toEqual(['main'])
    expect(breadcrumb(tour, 8)).toEqual(['main', 'handle_ticket', 'route', 'handle_billing'])
    expect(breadcrumb(tour, 16)).toEqual(['main', 'handle_ticket', 'route'])
    expect(breadcrumb(tour, last)).toEqual(['main'])
  })

  it('badges: uncertain, "1 of 3", shown before', () => {
    expect(badges(tour.stops[0])).toEqual([])
    expect(badges(tour.stops[8])).toEqual(['uncertain', '1 of 3'])
    expect(badges(tour.stops[18])).toEqual(['shown before'])
    expect(badges(tour.stops[16])).toEqual([]) // a return is not itself uncertain
  })
})

describe('follow', () => {
  const screen = { width: 800, height: 600 }
  it('knows when a box is outside the view', () => {
    const box = { x: 100, y: 100, width: 220, height: 80 }
    expect(outsideView(box, { x: 0, y: 0, zoom: 1 }, screen)).toBe(false)
    expect(outsideView(box, { x: -200, y: 0, zoom: 1 }, screen)).toBe(true)
    expect(outsideView({ ...box, x: 700 }, { x: 0, y: 0, zoom: 1 }, screen)).toBe(true)
    expect(outsideView({ ...box, x: 700 }, { x: 0, y: 0, zoom: 0.5 }, screen)).toBe(false)
  })
})
