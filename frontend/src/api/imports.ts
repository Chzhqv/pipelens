// Import endpoints.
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
  /** Left out for Python-only maps (and in answers from before other languages). Else 'mixed' (Python and
   * others), 'typescript' (also with some JavaScript), 'javascript', 'rust', ... or several joined by '+'. */
  language?: string
  /** Stage 4: the languages of this map that "Record a run" can run. Left out by older backends. */
  recordable?: string[]
  /** Stage 4: the binaries of a Rust package that has more than one (the dialog then asks which). */
  rust_bins?: string[]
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
