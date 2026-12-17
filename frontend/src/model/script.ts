/**
 * A run as a list of timed steps, whatever it came from: a recording of a real run, or a trace worked out by reading
 * the code. Real times differ by a factor of a million, so the stage time is a squeezed one: the order is real, short
 * and long stay tellable apart, and nothing is too quick to see.
 */
import type { RecordedEvent, Tour } from '../shared/api/types.gen'
import { findLink, type Graph } from './graph'

export type StepKind = 'call' | 'return' | 'error' | 'outside'

export interface RunStep {
  kind: StepKind
  /** The function called, ended, or making the outside call. */
  node: number
  /** Its caller, or -1 at the top. */
  from: number
  /** The link of the map this goes over, or -1: at the top, or a call the code reading did not find. */
  link: number
  depth: number
  /** Stage time in milliseconds. */
  at: number
  /** Calls: when the signal leaves the caller. It arrives at `at`. */
  leaves: number
  /** Real microseconds since the start, when measured. */
  us: number | null
  /** Where the call is written (a trace), or the function's first line (a recording). */
  line: number
  /** Why this step is less than sure, an error's type, or the library called. */
  note: string | null
  /** Cut text of the arguments or the result, when the recording was asked to keep them. */
  preview: string | null
}

/** One call from its start to its end, for the flame chart. */
export interface Span {
  node: number
  depth: number
  start: number
  end: number
  /** Number of the step that opened it. */
  step: number
  us: number | null
  failed: boolean
}

export interface RunScript {
  /** 'trace': a guess from reading the code. 'recording': one real run. */
  source: 'trace' | 'recording'
  steps: RunStep[]
  spans: Span[]
  duration: number
  depth: number
  /** Why it is shorter than the run, if it is. */
  cut: string | null
}

const CALL_MS = 320
const RETURN_MS = 90
const OUTSIDE_MS = 420
const MOST_MS = 900
const LONGEST_MS = 75_000
const LEAD_MS = 500
const TRAVEL_MS = 560
const SHORTEST_TRAVEL_MS = 260

/** Stage time before a step: a little for every step, more when real time passed. */
function pause(kind: StepKind, realUs: number | null): number {
  const base = kind === 'call' ? CALL_MS : kind === 'outside' ? OUTSIDE_MS : RETURN_MS
  if (realUs === null) return base
  return Math.min(MOST_MS, base * (0.5 + Math.log10(1 + realUs / 40) * 0.45))
}

/** Sets the stage times, pairs calls with their ends, and measures the whole. */
export function schedule(steps: RunStep[], source: RunScript['source'], cut: string | null): RunScript {
  let at = LEAD_MS
  let before: number | null = null
  for (const step of steps) {
    at += pause(step.kind, step.us === null || before === null ? null : Math.max(0, step.us - before))
    step.at = at
    before = step.us ?? before
  }
  const squeeze = Math.min(1, LONGEST_MS / at)
  const spans: Span[] = []
  const open: number[] = []
  steps.forEach((step, i) => {
    step.at *= squeeze
    if (step.kind === 'call') {
      // A signal leaves after its caller has fired. In a very dense run that would be too quick to see, so it leaves earlier.
      const callerAt = step.depth > 0 ? (spans[open[step.depth - 1]]?.start ?? 0) : 0
      step.leaves = Math.min(step.at - SHORTEST_TRAVEL_MS, Math.max(step.at - TRAVEL_MS, callerAt))
      open[step.depth] = spans.push({ node: step.node, depth: step.depth, start: step.at, end: -1, step: i, us: null, failed: false }) - 1
      open.length = step.depth + 1
    } else if (step.kind !== 'outside') {
      const span = spans[open[step.depth]]
      if (!span || span.end >= 0) return
      span.end = step.at
      span.failed = step.kind === 'error'
      const began = steps[span.step].us
      if (step.us !== null && began !== null) span.us = step.us - began
    }
  })
  const duration = (steps.at(-1)?.at ?? 0) + 900
  for (const span of spans) if (span.end < 0) span.end = duration - 500
  return { source, steps, spans, duration, depth: spans.reduce((deep, s) => Math.max(deep, s.depth + 1), 0), cut }
}

const linkOf = (graph: Graph, from: number, to: number) => (from >= 0 && to >= 0 ? findLink(graph, from, to) : -1)

interface Frame {
  node: number
  n: number
}

/**
 * Recorded events to steps. Functions the project graph does not know (node -1) are left out, and what they call is
 * shown as called by the nearest known function above them. Each thread has its own stack.
 */
export function stepsOfEvents(graph: Graph, events: RecordedEvent[]): RunStep[] {
  const stacks = new Map<number, Frame[]>()
  const steps: RunStep[] = []
  const step = (event: RecordedEvent, kind: StepKind, stack: Frame[], node: number): RunStep => {
    const known = stack.filter((f) => f.node >= 0)
    const from = known.at(-1)?.node ?? -1
    return {
      kind, node, from, link: linkOf(graph, from, node), depth: known.length, at: 0, leaves: 0, us: event.t_us, line: event.line,
      preview: event.preview ?? null,
      note: kind === 'error' ? (event.error ?? 'error') : (event.repeats ?? 1) > 1 ? `${event.repeats} times in a row` : null,
    }
  }
  for (const event of events) {
    const thread = event.thread ?? 0
    const stack = stacks.get(thread) ?? []
    stacks.set(thread, stack)
    if (event.kind === 'call') {
      const node = event.function ? (graph.functionById.get(event.function) ?? -1) : -1
      // The recorder may know the caller better than the order of events does (async code).
      const parent = event.parent == null ? -1 : stack.findIndex((f) => f.n === event.parent)
      if (parent >= 0) stack.length = parent + 1
      else stack.length = Math.min(stack.length, event.depth)
      if (node >= 0) steps.push(step(event, 'call', stack, node))
      stack.push({ node, n: event.n })
    } else {
      const at = event.call == null ? stack.length - 1 : stack.findLastIndex((f) => f.n === event.call)
      if (at < 0) continue
      const ended = stack[at]
      stack.length = at
      if (ended.node >= 0) steps.push(step(event, event.kind, stack, ended.node))
    }
  }
  return steps
}

export const scriptOfEvents = (graph: Graph, events: RecordedEvent[], cut: string | null = null) =>
  schedule(stepsOfEvents(graph, events), 'recording', cut)

export interface MissedCall {
  from: number
  to: number
  count: number
  /** The first step that shows it. */
  step: number
}

/** Calls that really happened and have no line on the map, in the order they first happened. A trace has none: it follows the map. */
export function missedCalls(script: RunScript): MissedCall[] {
  const found = new Map<string, MissedCall>()
  if (script.source === 'trace') return []
  script.steps.forEach((step, i) => {
    if (step.kind !== 'call' || step.from < 0 || step.link >= 0 || step.from === step.node) return
    const key = `${step.from}>${step.node}`
    const known = found.get(key)
    if (known) known.count += 1
    else found.set(key, { from: step.from, to: step.node, count: 1, step: i })
  })
  return [...found.values()]
}

/** A trace (the backend's "tour") to steps. A tour says which function we are in after each stop. */
export function scriptOfTour(graph: Graph, tour: Tour): RunScript {
  const steps: RunStep[] = []
  const stack: number[] = []
  for (const stop of tour.stops) {
    const node = graph.functionById.get(stop.function) ?? -1
    const base = { at: 0, leaves: 0, us: null, line: stop.line, preview: null }
    if (stop.kind === 'enter') {
      stack.length = Math.min(stack.length, stop.depth)
      const note = stop.option ? `one of ${stop.option[1]} possible targets` : stop.confidence === 'exact' ? null : stop.confidence
      const from = stack.at(-1) ?? -1
      steps.push({ ...base, kind: 'call', node, from, link: linkOf(graph, from, node), depth: stack.length, note })
      stack.push(node)
    } else if (stop.kind === 'external') {
      steps.push({ ...base, kind: 'outside', node, from: stack.at(-2) ?? -1, link: -1, depth: stack.length, note: 'leaves the project' })
    } else if (stack.length > 0) {
      const ended = stack.pop()!
      const from = stack.at(-1) ?? -1
      steps.push({ ...base, kind: 'return', node: ended, from, link: linkOf(graph, from, ended), depth: stack.length, note: null })
    }
  }
  return schedule(steps.filter((s) => s.node >= 0), 'trace', tour.cut ?? null)
}
