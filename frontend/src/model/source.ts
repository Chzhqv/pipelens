/** Lines of the imported project's files. Each range is asked for once. */
import { getSource } from '../shared/api/imports'
import type { Graph } from './graph'

interface Asked {
  promise: Promise<string[]>
  lines: string[] | null
}

const asked = new Map<string, Asked>()
const MOST_LINES = 2000
const KEPT = 400

function ask(importId: string, file: string, start: number, end: number): Asked {
  const last = Math.min(end, start + MOST_LINES - 1)
  const key = `${importId} ${file} ${start} ${last}`
  const known = asked.get(key)
  if (known) return known
  const made: Asked = { promise: getSource(importId, file, start, last).then((answer) => (made.lines = answer.lines)), lines: null }
  made.promise.catch(() => asked.delete(key)) // so that trying again asks again
  asked.set(key, made)
  if (asked.size > KEPT) asked.delete(asked.keys().next().value!)
  return made
}

export const sourceLines = (importId: string, file: string, start: number, end: number): Promise<string[]> => ask(importId, file, start, end).promise

/** A function's code. `lines` is there at once when it was asked for before, so a run does not flicker. */
export function codeOf(graph: Graph, f: number): Asked {
  const { file, line, end_line } = graph.functions[f]
  return ask(graph.importId, graph.files[file].path, line, Math.max(line, end_line))
}
