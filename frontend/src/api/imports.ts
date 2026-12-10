// Import endpoints (PLAN.md section 3.7).
import type { Flow } from '../flow/types.gen'
import type { Tour, TourStart } from '../tour/types'
import { getJson, sendJson } from './client'

export interface ImportRequest {
  path?: string
  git_url?: string
  include_snippets: boolean
  python_path?: string
}

export type ImportStatus = 'pending' | 'parsing' | 'naming' | 'done' | 'failed'

export interface ImportView {
  id: string
  status: ImportStatus
  source: string
  warnings: string[]
  no_entry_points: boolean
  flow: Flow | null
  error: string | null
  /** The project's language; older answers have none, and every import was Python then. */
  language?: string
}

export interface SourceLines {
  file: string
  start: number
  end: number
  lines: string[]
}

const importPath = (id: string) => `/imports/${encodeURIComponent(id)}`

export const createImport = (request: ImportRequest) => sendJson<{ import_id: string }>('POST', '/imports', request)
export const getImport = (id: string) => getJson<ImportView>(importPath(id))
export const getSource = (id: string, file: string, start: number, end: number) =>
  getJson<SourceLines>(`${importPath(id)}/source?${new URLSearchParams({ file, start: `${start}`, end: `${end}` })}`)
export const makeRunnable = (id: string, stepIds: string[]) =>
  sendJson<Flow>('POST', `${importPath(id)}/make-runnable`, { step_ids: stepIds })
export const getTourStarts = (id: string) => getJson<TourStart[]>(`${importPath(id)}/tour/starts`)
export const getTour = (id: string, start: string) =>
  getJson<Tour>(`${importPath(id)}/tour?${new URLSearchParams({ start })}`)
