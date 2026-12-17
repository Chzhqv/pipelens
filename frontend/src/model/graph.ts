/**
 * The project as numbers: functions, files and parts are indexes, and calls are typed arrays. Everything on screen
 * reads from this one object. It is built once per import and never changed.
 */
import { groupsOf, type Groups } from './groups'
import type { GraphExternal, GraphFile, GraphFunction, Part, PartLink, ProjectGraph } from '../shared/api/graph'

/** Links of each function in one flat list: those of function f are link[start[f]] up to link[start[f + 1]]. */
export interface Adjacency {
  start: Int32Array
  link: Int32Array
}

/** Different calls from one function to another are one link with a count. */
export interface Links {
  count: number
  from: Int32Array
  to: Int32Array
  calls: Uint16Array
  /** 0 exact, 1 likely, 2 unknown: the surest of the link's calls. */
  confidence: Uint8Array
  line: Int32Array
}

export interface Graph {
  importId: string
  project: string
  source: string
  parts: Part[]
  partLinks: PartLink[]
  files: GraphFile[]
  functions: GraphFunction[]
  externals: GraphExternal[]
  /** Part of each function, -1 when hidden. */
  partOf: Int16Array
  links: Links
  outgoing: Adjacency
  incoming: Adjacency
  /** Every single call of each function: indexes into raw.calls. A link stands for one or more of them. */
  sites: Adjacency
  /** How many other functions each function is linked with. */
  degree: Uint16Array
  /** Functions that belong together inside a part. */
  groups: Groups
  filesOfPart: number[][]
  functionsOfFile: number[][]
  functionById: Map<string, number>
  partByKey: Map<string, number>
  raw: ProjectGraph
}

function joinCalls({ caller, callee, line, confidence }: ProjectGraph['calls'], functions: number): Links {
  const seen = new Map<number, number>()
  const from: number[] = []
  const to: number[] = []
  const calls: number[] = []
  const sure: number[] = []
  const lines: number[] = []
  for (let i = 0; i < caller.length; i++) {
    const key = caller[i] * functions + callee[i]
    const at = seen.get(key)
    if (at === undefined) {
      seen.set(key, from.length)
      from.push(caller[i])
      to.push(callee[i])
      calls.push(1)
      sure.push(confidence[i])
      lines.push(line[i])
    } else {
      calls[at] += 1
      sure[at] = Math.min(sure[at], confidence[i])
    }
  }
  return {
    count: from.length,
    from: Int32Array.from(from),
    to: Int32Array.from(to),
    calls: Uint16Array.from(calls),
    confidence: Uint8Array.from(sure),
    line: Int32Array.from(lines),
  }
}

function adjacency(ends: ArrayLike<number>, functions: number): Adjacency {
  const start = new Int32Array(functions + 1)
  for (let i = 0; i < ends.length; i++) start[ends[i] + 1] += 1
  for (let f = 0; f < functions; f++) start[f + 1] += start[f]
  const next = start.slice()
  const link = new Int32Array(ends.length)
  for (let i = 0; i < ends.length; i++) link[next[ends[i]]++] = i
  return { start, link }
}

export function buildGraph(raw: ProjectGraph): Graph {
  const { files, functions, architecture } = raw
  const links = joinCalls(raw.calls, functions.length)
  const outgoing = adjacency(links.from, functions.length)
  const incoming = adjacency(links.to, functions.length)
  const filesOfPart: number[][] = architecture.parts.map(() => [])
  files.forEach((file, i) => filesOfPart[file.part]?.push(i))
  const functionsOfFile: number[][] = files.map(() => [])
  functions.forEach((f, i) => functionsOfFile[f.file].push(i))
  const degree = new Uint16Array(functions.length)
  for (let f = 0; f < functions.length; f++) {
    degree[f] = outgoing.start[f + 1] - outgoing.start[f] + incoming.start[f + 1] - incoming.start[f]
  }
  return {
    groups: groupsOf({ parts: architecture.parts, files, functions, filesOfPart, functionsOfFile }),
    importId: raw.import_id,
    project: raw.project,
    source: raw.source,
    parts: architecture.parts,
    partLinks: architecture.links,
    files,
    functions,
    externals: raw.externals,
    partOf: Int16Array.from(functions, (f) => files[f.file].part),
    links,
    outgoing,
    incoming,
    sites: adjacency(raw.calls.caller, functions.length),
    degree,
    filesOfPart,
    functionsOfFile,
    functionById: new Map(functions.map((f, i) => [f.id, i])),
    partByKey: new Map(architecture.parts.map((p, i) => [p.key, i])),
    raw,
  }
}

/** The links that start (`outgoing`) or end (`incoming`) at a function. */
export const linksOf = (side: Adjacency, f: number) => side.link.subarray(side.start[f], side.start[f + 1])

export const functionsOfPart = (graph: Graph, part: number) => graph.filesOfPart[part].flatMap((file) => graph.functionsOfFile[file])

/** Functions with the most links first: what most code goes through. Those without any are left out. */
export const mostLinked = (graph: Graph, functions: number[]) =>
  functions.filter((f) => graph.degree[f] > 0).sort((a, b) => graph.degree[b] - graph.degree[a] || a - b)

/** The link from one function to another, or -1. */
export function findLink(graph: Graph, from: number, to: number): number {
  for (const link of linksOf(graph.outgoing, from)) if (graph.links.to[link] === to) return link
  return -1
}

/** "BoardStore.append" → "append", for tight places. */
export const shortName = (name: string) => name.split(/\.|::/).at(-1) || name

/** How many functions can be reached from a function by calls, itself included. */
export function reach(graph: Graph, from: number): number {
  const seen = new Set([from])
  for (const f of seen) for (const link of linksOf(graph.outgoing, f)) seen.add(graph.links.to[link])
  return seen.size
}
