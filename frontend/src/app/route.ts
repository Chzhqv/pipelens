/** The address bar: "#/imp_123/map?at=fn:app.py:main". Reload, back and a copied link all bring the same view. */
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
