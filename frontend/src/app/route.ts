/** The address bar: "#/imp_123/map?at=fn:app.py:main". Reload, back and a copied link all bring the same view. */
import type { Graph } from '../model/graph'
import { PROJECT, type Target } from '../model/target'
import { type View, VIEWS } from '../model/workspace'

export interface Route {
  importId: string | null
  view: View
  at: string
}

export function readRoute(hash: string): Route {
  const [path, query = ''] = hash.replace(/^#\/?/, '').split('?')
  const [importId, view] = path.split('/')
  return { importId: importId ? decodeURIComponent(importId) : null, view: VIEWS.find((v) => v === view) ?? 'map', at: new URLSearchParams(query).get('at') ?? '' }
}

export function writeRoute({ importId, view, at }: Route): string {
  if (!importId) return '#/'
  return `#/${encodeURIComponent(importId)}/${view}${at ? `?${new URLSearchParams({ at })}` : ''}`
}

/** A target in words that mean the same after the project is imported again. */
export function nameTarget(graph: Graph, target: Target): string {
  if (target.kind === 'part') return `part:${graph.parts[target.index].key}`
  if (target.kind === 'file') return `file:${graph.files[target.index].path}`
  if (target.kind === 'function') return graph.functions[target.index].id
  if (target.kind === 'link') return `link:${graph.partLinks[target.index].source}>${graph.partLinks[target.index].target}`
  return ''
}

export function findTarget(graph: Graph, at: string): Target {
  const found = (kind: 'part' | 'file' | 'function' | 'link', index: number | undefined): Target => (index === undefined || index < 0 ? PROJECT : { kind, index })
  if (at.startsWith('part:')) return found('part', graph.partByKey.get(at.slice(5)))
  if (at.startsWith('file:')) return found('file', graph.files.findIndex((f) => f.path === at.slice(5)))
  if (at.startsWith('link:')) return found('link', graph.partLinks.findIndex((l) => `${l.source}>${l.target}` === at.slice(5)))
  return found('function', graph.functionById.get(at))
}
