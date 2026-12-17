/**
 * Where in the text a call is written. The importer knows the line a call starts on; the exact characters are found
 * here by the name of what is called. A call through another name (`import x as y`) has no such place: then it is null.
 */
import type { Graph } from './graph'
import { shortName } from './graph'

export interface Place {
  line: number
  /** Characters of that line, `to` not included. */
  from: number
  to: number
}

/** A call may go over several lines, with the name on a later one: `client\n  .messages\n  .create()`. */
const LINES_ON = 12
const PART_OF_NAME = /[\w$]/

/** The names a function can be called by in the code, the likeliest first. A constructor is called by its class. */
export function namesOf(name: string): string[] {
  const short = shortName(name)
  if (short !== 'constructor' && short !== '__init__') return [short]
  const owner = name.split(/\.|::/).at(-2)
  return [...(owner ? [owner] : []), short, 'super', 'cls']
}

function findName(text: string, name: string, called: boolean): number {
  for (let at = text.indexOf(name); at >= 0; at = text.indexOf(name, at + 1)) {
    const end = at + name.length
    if (PART_OF_NAME.test(text[at - 1] ?? '') || PART_OF_NAME.test(text[end] ?? '')) continue
    if (!called || /^\s*(\(|<|!\(|::<|\?\.\()/.test(text.slice(end))) return at
  }
  return -1
}

/** `lines` is the source from line `start` on. Looks on `line` first, and only then on the lines after it. */
export function placeOfCall(lines: string[], start: number, line: number, name: string): Place | null {
  const names = namesOf(name)
  const first = Math.max(0, line - start)
  for (const called of [true, false]) {
    for (let i = first; i < Math.min(lines.length, first + (called ? LINES_ON : 1)); i++) {
      for (const each of names) {
        const from = findName(lines[i], each, called)
        if (from >= 0) return { line: start + i, from, to: from + each.length }
      }
    }
  }
  return null
}

/** Every call written in a function, in the order of the code. */
export function callsWritten(graph: Graph, f: number): Array<{ to: number; line: number; sure: boolean }> {
  const { start, link: call } = graph.sites
  const { callee, line, confidence } = graph.raw.calls
  return Array.from(call.subarray(start[f], start[f + 1]), (i) => ({ to: callee[i], line: line[i], sure: confidence[i] === 0 })).sort((a, b) => a.line - b.line)
}
