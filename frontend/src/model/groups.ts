/**
 * The groups inside a part: functions that belong together stand on one side of their ball, under one name. The names
 * come from the code. A part is split along its folders, then its files, then the classes of a file, always the
 * largest group first, until the groups are small enough or there are enough of them.
 */
import type { Graph } from './graph'

/** What of a project is needed for it. */
type Source = Pick<Graph, 'parts' | 'files' | 'functions' | 'filesOfPart' | 'functionsOfFile'>

export interface Group {
  part: number
  name: string
  /** The file, when the group is one whole file. */
  file: number | null
  functions: number[]
}

export interface Groups {
  list: Group[]
  /** Group of each function, -1 when its part is not divided. */
  of: Int32Array
}

const MOST_GROUPS = 10
/** A group of fewer functions goes to the rest. */
const LEAST = 3
/** Smaller groups are not split any more. */
const SPLIT_ABOVE = 12
/** A group with more than this share of the part is split into this many pieces, also when there are many groups. */
const MUCH = 0.3
const PIECES = 4

/** A group while it is made: `depth` counts the path pieces all of it has in common. */
interface Draft {
  name: string
  depth: number
  functions: number[]
  /** It cannot be split further. */
  done: boolean
}

const stem = (file: string) => file.replace(/(?<=.)\.[^.]+$/, '')
const classOf = (name: string) => /^(.*)(?:\.|::)[^.:]+$/.exec(name)?.[1] ?? ''

function gather<K>(items: number[], keyOf: (f: number) => K): Map<K, number[]> {
  const found = new Map<K, number[]>()
  for (const f of items) {
    const key = keyOf(f)
    const list = found.get(key)
    if (list) list.push(f)
    else found.set(key, [f])
  }
  return found
}

/** One step down: by the next piece of the path, and in a single file by class. Null when there is nothing to tell apart. */
function split(graph: Source, draft: Draft): Draft[] | null {
  const pathOf = (f: number) => graph.files[graph.functions[f].file].path.split('/')
  const oneFile = new Set(draft.functions.map((f) => graph.functions[f].file)).size === 1
  if (oneFile) {
    const sizes = gather(draft.functions, (f) => classOf(graph.functions[f].name))
    // A class with a method or two belongs to its file.
    const classes = gather(draft.functions, (f) => {
      const name = classOf(graph.functions[f].name)
      return sizes.get(name)!.length < LEAST ? '' : name
    })
    if (classes.size < 2) return null
    return [...classes].map(([name, functions]) => ({ name: name || draft.name, depth: draft.depth, functions, done: true }))
  }
  // Folders that all of them share say nothing.
  let { depth } = draft
  while (new Set(draft.functions.map((f) => pathOf(f)[depth])).size === 1) depth += 1
  return [...gather(draft.functions, (f) => pathOf(f)[depth])].map(([piece, functions]) => {
    const isFile = pathOf(functions[0]).length === depth + 1
    return { name: isFile ? stem(piece) : piece, depth: depth + 1, functions, done: false }
  })
}

/** At most `most` of them: the smallest go together, and so do those that are too small for a name of their own. */
function join(drafts: Draft[], most: number, rest: string): Draft[] {
  const sorted = [...drafts].sort((a, b) => b.functions.length - a.functions.length)
  const small = sorted.filter((d, i) => d.name === rest || d.functions.length < LEAST || (sorted.length > most && i >= most - 1))
  if (small.length < 2) return sorted
  return [...sorted.filter((d) => !small.includes(d)), { name: rest, depth: 0, functions: small.flatMap((d) => d.functions), done: true }]
}

function groupsOfPart(graph: Source, part: number): Draft[] {
  const functions = graph.filesOfPart[part].flatMap((file) => graph.functionsOfFile[file])
  let drafts = split(graph, { name: graph.parts[part].name, depth: 0, functions, done: false })
  if (!drafts || functions.length <= LEAST * 2) return []
  drafts = join(drafts, MOST_GROUPS, 'other')
  for (;;) {
    const now: Draft[] = drafts
    const largest = now.filter((d) => !d.done && d.functions.length > SPLIT_ABOVE).sort((a, b) => b.functions.length - a.functions.length)[0]
    if (!largest) return join(drafts, MOST_GROUPS + PIECES, 'other')
    largest.done = true
    // One that holds much of the part is split in any case: the smallest others make room for it.
    const room = Math.max(MOST_GROUPS - drafts.length + 1, largest.functions.length > functions.length * MUCH ? PIECES : 0)
    const pieces = room > 1 ? split(graph, largest) : null
    const kept = pieces && join(pieces, room, `${largest.name} (other)`)
    if (kept && kept.length > 1) drafts = now.flatMap((d) => (d === largest ? kept : [d]))
  }
}

export function groupsOf(graph: Source): Groups {
  const of = new Int32Array(graph.functions.length).fill(-1)
  const list: Group[] = []
  graph.parts.forEach((_, part) => {
    const drafts = groupsOfPart(graph, part)
    if (drafts.length < 2) return // the name of the part says it all
    for (const { name, functions } of drafts) {
      const { file } = graph.functions[functions[0]]
      const whole = graph.functionsOfFile[file].length === functions.length && functions.every((f) => graph.functions[f].file === file)
      for (const f of functions) of[f] = list.length
      list.push({ part, name, file: whole ? file : null, functions })
    }
  })
  return { list, of }
}
