// The whole project in one answer, and the list of projects (plans/ui-calm-3d.md, section 4).
import { getJson, sendJson } from './client'
import type { ImportStatus } from './imports'
import type { Architecture, RecordedEvent, Recording } from './types.gen'

export type { Architecture } from './types.gen'
export type Part = Architecture['parts'][number]
export type PartLink = Architecture['links'][number]
export type Evidence = PartLink['evidence'][number]

export interface GraphFile {
  path: string
  /** Index into `architecture.parts`; -1 when its part is hidden. */
  part: number
  language: string
}

export interface GraphFunction {
  id: string
  name: string
  /** Index into `files`. */
  file: number
  line: number
  end_line: number
  kind: 'function' | 'method' | 'module'
  on_map: boolean
  entry: boolean
  doc: string
}

export interface GraphExternal {
  function: number
  kind: 'llm_call' | 'http_call'
  library: string
  api: string
  line: number
}

export interface ProjectGraph {
  import_id: string
  project: string
  source: string
  architecture: Architecture
  files: GraphFile[]
  functions: GraphFunction[]
  /** Parallel columns: call number i goes from function caller[i] to function callee[i]. */
  calls: { caller: number[]; callee: number[]; line: number[]; confidence: number[] }
  externals: GraphExternal[]
}

export interface ImportSummary {
  id: string
  name: string
  source: string
  status: ImportStatus
  created_at: string | null
  error: string | null
  /** False for an import made before whole-project facts were stored: import it again. */
  has_graph: boolean
  functions: number
  files: number
  languages: string[]
  recordings: number
}

export interface LiveEvents {
  status: Recording['status']
  cursor: string
  events: RecordedEvent[]
  more: boolean
}

const one = (id: string) => `/imports/${encodeURIComponent(id)}`

export const listImports = () => getJson<ImportSummary[]>('/imports')
export const getGraph = (id: string) => getJson<ProjectGraph>(`${one(id)}/graph`)
export const putEdits = (id: string, edits: Architecture['edits']) =>
  sendJson<Architecture>('PUT', `${one(id)}/architecture/edits`, { edits })
export const getLiveEvents = (id: string, recording: string, after?: string) =>
  getJson<LiveEvents>(`${one(id)}/recordings/${encodeURIComponent(recording)}/events${after ? `?${new URLSearchParams({ after })}` : ''}`)
