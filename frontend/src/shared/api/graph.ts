// The whole project in one answer, and the list of projects (plans/ui-calm-3d.md, section 4).
import { getJson, sendJson } from './client'
import type { Architecture, ImportListItem, LiveEvents, ProjectGraph } from './types.gen'

export type { Architecture } from './types.gen'
export type Part = Architecture['parts'][number]
export type PartLink = Architecture['links'][number]
export type Evidence = PartLink['evidence'][number]

export type { GraphExternal, GraphFile, GraphFunction, ProjectGraph } from './types.gen'
export type ImportSummary = ImportListItem

const one = (id: string) => `/imports/${encodeURIComponent(id)}`

export const listImports = () => getJson<ImportSummary[]>('/imports')
export const getGraph = (id: string) => getJson<ProjectGraph>(`${one(id)}/graph`)
export const putEdits = (id: string, edits: Architecture['edits']) =>
  sendJson<Architecture>('PUT', `${one(id)}/architecture/edits`, { edits })
export const getLiveEvents = (id: string, recording: string, after?: string) =>
  getJson<LiveEvents>(`${one(id)}/recordings/${encodeURIComponent(recording)}/events${after ? `?${new URLSearchParams({ after })}` : ''}`)
