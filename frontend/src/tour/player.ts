/**
 * The walkthrough player, as pure functions: where we are, where Next and Back go, and
 * which boxes and edges are active or already visited. No React, no timers.
 */
import type { RecordedStop, RecordedTour } from '../recording/types'
import type { PlayableTour as Tour, PlayableStop, TourStop } from './types'

export type Speed = 0.5 | 1 | 2
export const SPEEDS: Speed[] = [0.5, 1, 2]

/** Seconds a stop is shown at 1×: a return is quick, a call or an external call is slower. */
export const STOP_SECONDS = { enter: 1.2, external: 1.2, return: 0.5 } as const

export const FIXED_NOTE =
  'This walkthrough is a guess from reading the code. Nothing was run. The real order can differ: branches, loops and dynamic calls are not known.'

/** The note shown instead of FIXED_NOTE while a recorded run is played. */
export const RECORDED_NOTE = 'This is a recording of one real run. Another run, with other input, can take another path.'

export const isRecorded = (tour: Tour): tour is RecordedTour => tour.source === 'trace'

/** The label in the bar: what kind of walkthrough this is. */
export const sourceLabel = (recorded: boolean) => (recorded ? 'Recorded run' : 'Guess')

/** The fixed note for a walkthrough of this kind. */
export const noteFor = (recorded: boolean) => (recorded ? RECORDED_NOTE : FIXED_NOTE)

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
    backwards: stop.backwards,
    visitedNodes,
    visitedEdges,
  }
}

/**
 * "fn:support_bot.main.handle_ticket" → "handle_ticket". Ids of other languages carry a tag and the
 * file: "fn:ts:src/bot.ts:handleTicket" → "handleTicket", "fn:rs:src/bot.rs:Bot::handle_ticket" →
 * "Bot::handle_ticket".
 */
export const functionName = (id: string) => {
  const tagged = /^fn:[a-z]+:[^:]+:(.+)$/.exec(id)
  if (tagged) return tagged[1]
  return id.replace(/^fn:/, '').split('.').at(-1) ?? id
}

/** The call stack at stop `at`, outermost first: ["main", "handle_ticket", "route"]. */
export function breadcrumb(tour: Tour, at: number): string[] {
  const stack: string[] = []
  for (const stop of tour.stops.slice(0, at + 1)) {
    stack.length = Math.min(stack.length, stop.depth)
    stack[stop.depth] = functionName(stop.function)
  }
  return stack.filter((name) => name !== undefined)
}

/** A recorded stop the backend marks as run off the main thread (Stage 4 plays every thread). */
const ranOffMainThread = (stop: TourStop) => {
  const thread = (stop as { thread?: unknown }).thread
  return typeof thread === 'number' && thread !== 0
}

/** Badges for a stop: "uncertain", "1 of 3", "shown before", "other thread". */
export function badges(stop: TourStop): string[] {
  const result: string[] = []
  if (stop.confidence !== 'exact' && stop.kind !== 'return') result.push('uncertain')
  if (stop.option) result.push(`${stop.option[0]} of ${stop.option[1]}`)
  if (stop.seen_at !== null) result.push('shown before')
  if (ranOffMainThread(stop)) result.push('other thread')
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

/** One decimal, ties to even, as Python's format does: 1.25 → "1.2", 1.35 → "1.4". */
function oneDecimal(value: number): string {
  const tenths = value * 10
  const floor = Math.floor(tenths)
  const tie = Math.abs(tenths - floor - 0.5) < 1e-9
  return ((tie ? (floor % 2 === 0 ? floor : floor + 1) : Math.round(tenths)) / 10).toFixed(1)
}

/**
 * The same wording as the backend's stop texts (recording/to_tour.py `took`):
 * 850 → "850 µs", 3_000 → "3 ms", 1_500 → "1.5 ms", 12_345 → "12 ms", 2_400_000 → "2.4 s".
 */
export function formatDuration(us: number): string {
  if (us < 1000) return `${Math.round(us)} µs`
  if (us < 10_000) return `${oneDecimal(us / 1000).replace(/\.0$/, '')} ms`
  if (us < 1_000_000) return `${Math.floor(us / 1000)} ms`
  return `${oneDecimal(us / 1_000_000)} s`
}

const isRecordedStop = (stop: PlayableStop): stop is RecordedStop => 'repeats' in stop

/**
 * What a recorded stop adds beyond its sentence: "Took 3 ms", "The call took 3 ms" (on a return),
 * "12 times in a row". A fact the sentence already says is left out. Empty for a guessed stop.
 */
export function stopFacts(stop: PlayableStop): string[] {
  if (!isRecordedStop(stop)) return []
  const facts: string[] = []
  if (stop.duration_us !== null && stop.duration_us !== undefined && !/\btook\b/i.test(stop.text)) {
    facts.push(`${stop.kind === 'return' ? 'The call took' : 'Took'} ${formatDuration(stop.duration_us)}`)
  }
  if (stop.repeats > 1 && !/times in a row/i.test(stop.text)) facts.push(`${stop.repeats} times in a row`)
  return facts
}

/** The short preview of values on a recorded stop, when previews were on. */
export const stopPreview = (stop: PlayableStop): string | null => (isRecordedStop(stop) ? (stop.preview ?? null) : null)
