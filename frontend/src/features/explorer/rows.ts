/** The explorer's tree as a flat list of rows. Pure, so it is easy to test. */
import type { Graph } from '../../model/graph'
import { nameTarget } from '../../model/names'
import { findByName } from '../../model/search'
import type { Target } from '../../model/target'
import { splitPath } from '../../shared/format'

export interface Row {
  /** Still names the same thing when the parts change and get other numbers. */
  key: string
  target: Target & { index: number }
  level: 1 | 2 | 3
  /** Its number among its neighbours, from 1, and how many they are: most rows are not on the page. */
  seat: [number, number]
  name: string
  /** Small and dim, after the name. */
  detail: string
  /** null: nothing inside. */
  open: boolean | null
}

export const keyOf = (graph: Graph, target: Target) => nameTarget(graph, target)

const MOST_FOUND = 400

export function treeRows(graph: Graph, open: ReadonlySet<string>): Row[] {
  const rows: Row[] = []
  graph.parts.forEach((part, p) => {
    const target = { kind: 'part', index: p } as const
    const key = keyOf(graph, target)
    rows.push({ key, target, level: 1, seat: [p + 1, graph.parts.length], name: part.name, detail: `${part.counts.functions}`, open: open.has(key) })
    if (!open.has(key)) return
    graph.filesOfPart[p].forEach((file, i, files) => {
      const inside = graph.functionsOfFile[file]
      const fileTarget = { kind: 'file', index: file } as const
      const fileKey = keyOf(graph, fileTarget)
      const [folder, name] = splitPath(graph.files[file].path)
      const isOpen = open.has(fileKey)
      rows.push({ key: fileKey, target: fileTarget, level: 2, seat: [i + 1, files.length], name, detail: folder, open: inside.length ? isOpen : null })
      if (!isOpen) return
      inside.forEach((f, k) => {
        const own = { kind: 'function', index: f } as const
        rows.push({ key: keyOf(graph, own), target: own, level: 3, seat: [k + 1, inside.length], name: graph.functions[f].name, detail: '', open: null })
      })
    })
  })
  return rows
}

/** Files and functions with that name, as one flat list. */
export const foundRows = (graph: Graph, text: string): Row[] =>
  findByName(graph, text, MOST_FOUND, false).map((target, i, all) => {
    const path = graph.files[target.kind === 'file' ? target.index : graph.functions[target.index].file].path
    const [folder, name] = splitPath(path)
    const isFile = target.kind === 'file'
    return { key: keyOf(graph, target), target, level: 1, seat: [i + 1, all.length], name: isFile ? name : graph.functions[target.index].name, detail: isFile ? folder : name, open: null }
  })
