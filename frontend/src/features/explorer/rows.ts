/** The explorer's tree as a flat list of rows. Pure, so it is easy to test. */
import type { Graph } from '../../model/graph'
import { findByName } from '../../model/search'
import type { Target } from '../../model/target'
import { splitPath } from '../../shared/format'

export interface Row {
  key: string
  target: Target & { index: number }
  level: 1 | 2 | 3
  name: string
  /** Small and dim, after the name. */
  detail: string
  /** null: nothing inside. */
  open: boolean | null
}

/** Parts by their own key: hiding one gives the others new numbers, and the tree must stay open where it was. */
export const keyOf = (graph: Graph, target: Target) =>
  target.kind === 'project' ? 'project' : target.kind === 'part' ? `part ${graph.parts[target.index].key}` : `${target.kind}${target.index}`

const MOST_FOUND = 400

/** "src/daemon/" for files that are all somewhere below it. */
export function commonFolder(paths: string[]): string {
  if (!paths.length) return ''
  let common = splitPath(paths[0])[0]
  for (const path of paths) while (!path.startsWith(common)) common = common.slice(0, common.lastIndexOf('/', common.length - 2) + 1)
  return common
}

export function treeRows(graph: Graph, open: ReadonlySet<string>): Row[] {
  const rows: Row[] = []
  graph.parts.forEach((part, p) => {
    const target = { kind: 'part', index: p } as const
    const key = keyOf(graph, target)
    rows.push({ key, target, level: 1, name: part.name, detail: `${part.counts.functions}`, open: open.has(key) })
    if (!open.has(key)) return
    const common = commonFolder(graph.filesOfPart[p].map((file) => graph.files[file].path))
    for (const file of graph.filesOfPart[p]) {
      const inside = graph.functionsOfFile[file]
      const fileKey = `file${file}`
      const [folder, name] = splitPath(graph.files[file].path)
      const isOpen = open.has(fileKey)
      rows.push({ key: fileKey, target: { kind: 'file', index: file }, level: 2, name, detail: folder.slice(common.length) || `${inside.length}`, open: inside.length ? isOpen : null })
      if (!isOpen) continue
      for (const f of inside) rows.push({ key: `function${f}`, target: { kind: 'function', index: f }, level: 3, name: graph.functions[f].name, detail: '', open: null })
    }
  })
  return rows
}

/** Files and functions with that name, as one flat list. */
export const foundRows = (graph: Graph, text: string): Row[] =>
  findByName(graph, text, MOST_FOUND, false).map((target) => {
    const path = graph.files[target.kind === 'file' ? target.index : graph.functions[target.index].file].path
    const [folder, name] = splitPath(path)
    const isFile = target.kind === 'file'
    return { key: keyOf(graph, target), target, level: 1, name: isFile ? name : graph.functions[target.index].name, detail: isFile ? folder : name, open: null }
  })
