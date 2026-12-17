/** Lines of the imported project's files. Each range is asked for once. */
import { getSource } from '../shared/api/imports'

const asked = new Map<string, Promise<string[]>>()
const MOST_LINES = 2000
const KEPT = 200

export function sourceLines(importId: string, file: string, start: number, end: number): Promise<string[]> {
  const last = Math.min(end, start + MOST_LINES - 1)
  const key = `${importId} ${file} ${start} ${last}`
  const known = asked.get(key)
  if (known) return known
  const wanted = getSource(importId, file, start, last).then((answer) => answer.lines)
  wanted.catch(() => asked.delete(key)) // so that trying again asks again
  asked.set(key, wanted)
  if (asked.size > KEPT) asked.delete(asked.keys().next().value!)
  return wanted
}
