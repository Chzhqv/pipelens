/**
 * The walkthrough player, as pure functions: where we are, where Next and Back go, and
 * which boxes and edges are active or already visited. No React, no timers.
 */
import type { Tour, TourStop } from './types'

export type Speed = 0.5 | 1 | 2
export const SPEEDS: Speed[] = [0.5, 1, 2]

/** Seconds a stop is shown at 1×: a return is quick, a call or an external call is slower. */
export const STOP_SECONDS = { enter: 1.2, external: 1.2, return: 0.5 } as const

export const FIXED_NOTE =
  'This walkthrough is a guess from reading the code. Nothing was run. The real order can differ: branches, loops and dynamic calls are not known.'

/** Indexes are 0-based; stop numbers on screen (`TourStop.n`) are 1-based. */
const clamp = (index: number, tour: Tour) => Math.min(Math.max(index, 0), Math.max(tour.stops.length - 1, 0))

export const next = (tour: Tour, at: number) => clamp(at + 1, tour)
export const back = (tour: Tour, at: number) => clamp(at - 1, tour)
/** Jump to stop number `n` (1-based), kept inside the tour. */
export const jump = (tour: Tour, n: number) => clamp(n - 1, tour)
export const isLast = (tour: Tour, at: number) => at >= tour.stops.length - 1

/** How long stop `at` stays on screen, in milliseconds. */
export const stopMs = (stop: TourStop, speed: Speed) => (STOP_SECONDS[stop.kind] * 1000) / speed

/** The first stop in a box, or -1 when the tour never comes there. */
export const firstStopIn = (tour: Tour, nodeId: string) => tour.stops.findIndex((s) => s.node_id === nodeId)

/** What the map shows at one stop. */
export interface Place {
  stop: TourStop
  activeNode: string
  /** The edge the dot travels on to reach this stop, if any. */
  activeEdge: string | null
  backwards: boolean
  /** Boxes and edges seen at earlier stops, without the active ones. */
  visitedNodes: Set<string>
  visitedEdges: Set<string>
}

export function placeAt(tour: Tour, at: number): Place | null {
  const stop = tour.stops[at]
  if (!stop) return null
  const visitedNodes = new Set<string>()
  const visitedEdges = new Set<string>()
  for (const earlier of tour.stops.slice(0, at)) {
    visitedNodes.add(earlier.node_id)
    if (earlier.edge_id) visitedEdges.add(earlier.edge_id)
  }
  visitedNodes.delete(stop.node_id)
  if (stop.edge_id) visitedEdges.delete(stop.edge_id)
  return {
    stop,
    activeNode: stop.node_id,
    activeEdge: stop.edge_id,
    backwards: stop.backwards ?? stop.kind === 'return',
    visitedNodes,
    visitedEdges,
  }
}

/** "fn:support_bot.main.handle_ticket" → "handle_ticket". */
export const functionName = (id: string) => id.replace(/^fn:/, '').split('.').at(-1) ?? id

/** The call stack at stop `at`, outermost first: ["main", "handle_ticket", "route"]. */
export function breadcrumb(tour: Tour, at: number): string[] {
  const stack: string[] = []
  for (const stop of tour.stops.slice(0, at + 1)) {
    stack.length = Math.min(stack.length, stop.depth)
    stack[stop.depth] = functionName(stop.function)
  }
  return stack.filter((name) => name !== undefined)
}

/** Badges for a stop: "uncertain", "1 of 3", "shown before". */
export function badges(stop: TourStop): string[] {
  const result: string[] = []
  if (stop.confidence !== 'exact' && stop.kind !== 'return') result.push('uncertain')
  if (stop.option) result.push(`${stop.option[0]} of ${stop.option[1]}`)
  if (stop.seen_at !== null) result.push('shown before')
  return result
}

export interface Rect {
  x: number
  y: number
  width: number
  height: number
}

/** True when a box (in flow coordinates) is not wholly inside the visible part of the canvas. */
export function outsideView(box: Rect, viewport: { x: number; y: number; zoom: number }, screen: { width: number; height: number }) {
  const left = box.x * viewport.zoom + viewport.x
  const top = box.y * viewport.zoom + viewport.y
  const right = left + box.width * viewport.zoom
  const bottom = top + box.height * viewport.zoom
  return left < 0 || top < 0 || right > screen.width || bottom > screen.height
}
