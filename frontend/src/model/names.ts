/** Names for what is looked at that still mean the same after the project is imported again, or its parts changed. */
import type { Graph } from './graph'
import { PROJECT, type Target } from './target'

export function nameTarget(graph: Graph, target: Target): string {
  if (target.kind === 'part') return `part:${graph.parts[target.index].key}`
  if (target.kind === 'file') return `file:${graph.files[target.index].path}`
  if (target.kind === 'function') return graph.functions[target.index].id
  if (target.kind === 'link') return `link:${graph.partLinks[target.index].source}>${graph.partLinks[target.index].target}`
  return ''
}

/** The target of a name, or the whole project when it is gone. */
export function findTarget(graph: Graph, name: string): Target {
  const found = (kind: 'part' | 'file' | 'function' | 'link', index: number | undefined): Target => (index === undefined || index < 0 ? PROJECT : { kind, index })
  if (name.startsWith('part:')) return found('part', graph.partByKey.get(name.slice(5)))
  if (name.startsWith('file:')) return found('file', graph.files.findIndex((f) => f.path === name.slice(5)))
  if (name.startsWith('link:')) return found('link', graph.partLinks.findIndex((l) => `${l.source}>${l.target}` === name.slice(5)))
  return found('function', graph.functionById.get(name))
}
