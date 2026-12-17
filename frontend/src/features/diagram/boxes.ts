/** What the flat diagram shows: the parts of the project, or the files of one part with the parts around it. */
import type { Graph } from '../../model/graph'
import type { Target } from '../../model/target'
import { plural, splitPath } from '../../shared/format'

export interface Box {
  id: string
  target: Target
  part: number
  name: string
  detail: string
  /** A part around the one that is open: smaller, and one click opens it. */
  around: boolean
}

export interface Arrow {
  id: string
  from: string
  to: string
  calls: number
  imports: number
  sure: boolean
  target: Target | null
}

export interface Drawing {
  boxes: Box[]
  arrows: Arrow[]
  /** Box of each function, or -1; arrow of each link, or -1: so a run can light them up. */
  boxOf: Int32Array
  arrowOf: Int32Array
  left: number
}

const MOST_FILES = 36

export function drawingOf(graph: Graph, inside: number | null): Drawing {
  return inside === null ? ofParts(graph) : ofFiles(graph, inside)
}

/** Joins the links of the map by the boxes at their ends. */
function joinLinks(graph: Graph, boxes: Box[], boxOf: Int32Array, arrows: Arrow[]): Int32Array {
  const known = new Map(arrows.map((arrow, i) => [`${arrow.from}>${arrow.to}`, i]))
  const arrowOf = new Int32Array(graph.links.count).fill(-1)
  for (let link = 0; link < graph.links.count; link++) {
    const [a, b] = [boxOf[graph.links.from[link]], boxOf[graph.links.to[link]]]
    if (a < 0 || b < 0 || a === b || (boxes[a].around && boxes[b].around)) continue
    const key = `${boxes[a].id}>${boxes[b].id}`
    let at = known.get(key)
    if (at === undefined) {
      at = arrows.push({ id: key, from: boxes[a].id, to: boxes[b].id, calls: 0, imports: 0, sure: true, target: null }) - 1
      known.set(key, at)
    }
    arrowOf[link] = at
    if (arrows[at].target === null) arrows[at].calls += graph.links.calls[link]
  }
  return arrowOf
}

function ofParts(graph: Graph): Drawing {
  const boxes = graph.parts.map((part, i): Box => ({
    id: part.key, target: { kind: 'part', index: i }, part: i, name: part.name, around: false,
    detail: `${plural(part.counts.files, 'file')}, ${plural(part.counts.functions, 'function')}`,
  }))
  const arrows = graph.partLinks.map((link, i): Arrow => ({
    id: `${link.source}>${link.target}`, from: link.source, to: link.target, calls: link.calls, imports: link.imports,
    sure: link.confidence === 'exact', target: { kind: 'link', index: i },
  }))
  const boxOf = Int32Array.from(graph.partOf)
  return { boxes, boxOf, arrowOf: joinLinks(graph, boxes, boxOf, arrows), arrows, left: 0 }
}

function ofFiles(graph: Graph, inside: number): Drawing {
  const weight = (file: number) => graph.functionsOfFile[file].reduce((sum, f) => sum + graph.degree[f], 0)
  const files = [...graph.filesOfPart[inside]].sort((a, b) => weight(b) - weight(a)).slice(0, MOST_FILES)
  const boxes = files.map((file): Box => {
    const [folder, name] = splitPath(graph.files[file].path)
    return { id: `file${file}`, target: { kind: 'file', index: file }, part: inside, name, detail: `${plural(graph.functionsOfFile[file].length, 'function')}, ${folder || 'top folder'}`, around: false }
  })
  const seat = new Map(files.map((file, i) => [file, i]))
  const linked = new Set<number>()
  for (let link = 0; link < graph.links.count; link++) {
    const [a, b] = [graph.partOf[graph.links.from[link]], graph.partOf[graph.links.to[link]]]
    if (a === inside && b >= 0 && b !== a) linked.add(b)
    if (b === inside && a >= 0 && a !== b && graph.parts[a].kind === 'code') linked.add(a)
  }
  const around = new Map([...linked].sort((a, b) => a - b).map((part) => {
    const { key, name } = graph.parts[part]
    return [part, boxes.push({ id: key, target: { kind: 'part', index: part }, part, name, detail: '', around: true }) - 1]
  }))
  const boxOf = Int32Array.from(graph.functions, (f, i) => seat.get(f.file) ?? around.get(graph.partOf[i]) ?? -1)
  const arrows: Arrow[] = []
  return { boxes, boxOf, arrowOf: joinLinks(graph, boxes, boxOf, arrows), arrows, left: graph.filesOfPart[inside].length - files.length }
}
