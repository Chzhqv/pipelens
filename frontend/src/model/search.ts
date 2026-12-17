/** Finding parts, files and functions by name. */
import type { Graph } from './graph'
import type { Target } from './target'

export type Found = Target & { kind: 'part' | 'file' | 'function'; index: number }

/** Every word typed must be in the name. Names that start with the first word come first, then short and well-linked ones. */
export function findByName(graph: Graph, text: string, most: number, parts = true): Found[] {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean)
  if (!words.length) return []
  const found: Array<{ target: Found; score: number }> = []
  const test = (target: Found, full: string, last: string, bonus: number) => {
    const name = full.toLowerCase()
    if (!words.every((word) => name.includes(word))) return
    const end = last.toLowerCase()
    const start = end === words[0] ? -80 : end.startsWith(words[0]) ? 0 : end.includes(words[0]) ? 60 : 120
    found.push({ target, score: start + last.length - bonus })
  }
  if (parts) graph.parts.forEach((part, index) => test({ kind: 'part', index }, part.name, part.name, 40))
  graph.files.forEach((file, index) => {
    if (file.part >= 0) test({ kind: 'file', index }, file.path, file.path.slice(file.path.lastIndexOf('/') + 1), 10)
  })
  graph.functions.forEach((f, index) => {
    if (graph.partOf[index] >= 0) test({ kind: 'function', index }, f.name, f.name.slice(Math.max(f.name.lastIndexOf('.'), f.name.lastIndexOf(':')) + 1), Math.min(20, graph.degree[index]))
  })
  return found.sort((a, b) => a.score - b.score).slice(0, most).map((f) => f.target)
}
