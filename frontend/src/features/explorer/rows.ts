/** The explorer's tree as a flat list of rows. Pure, so it is easy to test. */
import type { Graph } from '../../model/graph'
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

export const keyOf = (target: Target) => (target.kind === 'project' ? 'project' : `${target.kind}${target.index}`)

const MOST_FOUND = 400

export function treeRows(graph: Graph, open: ReadonlySet<string>): Row[] {
  const rows: Row[] = []
  graph.parts.forEach((part, p) => {
    const key = `part${p}`
    rows.push({ key, target: { kind: 'part', index: p }, level: 1, name: part.name, detail: `${part.counts.functions}`, open: open.has(key) })
    if (!open.has(key)) return
    for (const file of graph.filesOfPart[p]) {
      const inside = graph.functionsOfFile[file]
      const fileKey = `file${file}`
      const [folder, name] = splitPath(graph.files[file].path)
      const isOpen = open.has(fileKey)
      rows.push({ key: fileKey, target: { kind: 'file', index: file }, level: 2, name, detail: folder, open: inside.length ? isOpen : null })
      if (!isOpen) continue
      for (const f of inside) rows.push({ key: `function${f}`, target: { kind: 'function', index: f }, level: 3, name: graph.functions[f].name, detail: '', open: null })
    }
  })
  return rows
}

/** Files and functions whose name holds every word typed, best first. */
export function foundRows(graph: Graph, text: string): Row[] {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean)
  const found: Array<Row & { score: number }> = []
  const test = (name: string) => (words.every((w) => name.toLowerCase().includes(w)) ? name.length + (name.toLowerCase().startsWith(words[0]) ? 0 : 100) : -1)
  graph.files.forEach((file, i) => {
    const score = file.part < 0 ? -1 : test(file.path)
    const [folder, name] = splitPath(file.path)
    if (score >= 0) found.push({ key: `file${i}`, target: { kind: 'file', index: i }, level: 1, name, detail: folder, open: null, score })
  })
  graph.functions.forEach((f, i) => {
    const score = graph.partOf[i] < 0 ? -1 : test(f.name)
    if (score >= 0) found.push({ key: `function${i}`, target: { kind: 'function', index: i }, level: 1, name: f.name, detail: splitPath(graph.files[f.file].path)[1], open: null, score })
  })
  return found.sort((a, b) => a.score - b.score).slice(0, MOST_FOUND)
}
