/**
 * A chain of calls: functions, each with the call that leads to the next one. The code windows on the map show it.
 * During a run it is the calls that are open now; otherwise it is the way a person went by clicking on calls.
 */
import { callsWritten } from './callSite'
import { findLink, type Graph } from './graph'
import type { RunScript } from './script'

export interface ChainCall {
  to: number
  /** Where it is written, in the caller's file. Null: the code does not say. */
  line: number | null
  /** In how many places the caller calls it. With more than one, a recording does not say which: then `line` is a guess. */
  places: number
  /** 'now': we are inside it. 'next': the run goes there next. 'done': it has returned. */
  state: 'now' | 'next' | 'done'
}

export interface Frame {
  node: number
  call: ChainCall | null
}

export const MOST_FRAMES = 4
/** How far back a guess about the line looks at the calls before. */
const LOOK_BACK = 400

const linesOf = (graph: Graph, from: number, to: number) =>
  from < 0 ? [] : [...new Set(callsWritten(graph, from).filter((c) => c.to === to).map((c) => c.line))]

/** Where the call of this step is written. A recording knows only who called whom: of several places, the next in order is taken. */
function writtenAt(graph: Graph, script: RunScript, at: number, parent: number): Pick<ChainCall, 'line' | 'places'> {
  const step = script.steps[at]
  if (script.source === 'trace') return { line: step.line, places: 1 }
  const lines = linesOf(graph, step.from, step.node)
  if (lines.length < 2) return { line: lines[0] ?? null, places: lines.length }
  let line = 0
  for (let i = Math.max(parent + 1, at - LOOK_BACK); i <= at; i++) {
    const { kind, depth, from, node } = script.steps[i]
    if (kind !== 'call' || depth !== step.depth) continue
    const places = node === step.node ? lines : linesOf(graph, from, node)
    line = places.find((l) => l > line) ?? places[0] ?? line
  }
  return { line, places: lines.length }
}

/** The innermost open calls at step `at`, the outermost of them first. */
export function framesOfRun(graph: Graph, script: RunScript, at: number, most = MOST_FRAMES): Frame[] {
  const { steps } = script
  const open: number[] = []
  let depth = Infinity
  // The last call made from the innermost open function, and it has returned.
  let done = -1
  for (let i = Math.min(at, steps.length - 1); i >= 0 && depth > 0 && open.length < most; i--) {
    const step = steps[i]
    if (step.kind !== 'call') depth = Math.min(depth, step.depth)
    else if (step.depth < depth) {
      open.unshift(i)
      depth = step.depth
    } else if (open.length === 0 && step.depth === depth && done < 0) done = i
  }
  if (open.length === 0) return []
  const last = open.length - 1
  const inner = steps[open[last]]
  const next = steps[at + 1]?.kind === 'call' && steps[at + 1].depth === inner.depth + 1 ? at + 1 : -1
  return open.map((i, k): Frame => {
    const call = k < last ? open[k + 1] : next >= 0 ? next : done
    if (call < 0) return { node: steps[i].node, call: null }
    const state = k < last ? 'now' : next >= 0 ? 'next' : 'done'
    return { node: steps[i].node, call: { to: steps[call].node, ...writtenAt(graph, script, call, i), state } }
  })
}

/** The way a person went, after they looked at another function: on from the last one if that calls it, back if they were there before, else a new way. */
export function trailTo(graph: Graph, trail: Frame[], node: number): Frame[] {
  const before = trail.findIndex((f) => f.node === node)
  if (before >= 0) return before === trail.length - 1 ? trail : [...trail.slice(0, before), { node, call: null }]
  const last = trail.at(-1)
  if (!last || findLink(graph, last.node, node) < 0) return [{ node, call: null }]
  return follow(trail, trail.length - 1, node, linesOf(graph, last.node, node)[0] ?? null)
}

/** The same, through one written call: the one at `line` in frame `at`. */
export const follow = (trail: Frame[], at: number, to: number, line: number | null): Frame[] =>
  [...trail.slice(0, at), { node: trail[at].node, call: { to, line, places: 1, state: 'now' as const } }, { node: to, call: null }].slice(-MOST_FRAMES)
