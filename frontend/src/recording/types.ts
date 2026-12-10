/**
 * A recorded run (plan "walkthrough stage 2", sections 2, 5 and 6).
 * Hand-written until the generated types from schema/recording.schema.json are merged.
 */
import type { TourStop } from '../flow/types.gen'

export type RecordingStatus = 'running' | 'finished' | 'timeout' | 'stopped' | 'failed' | 'limit'
export type RecordingLanguage = 'python' | 'typescript' | 'javascript' | 'rust'

export interface RecordedEvent {
  n: number
  kind: 'call' | 'return' | 'error'
  name: string
  file: string
  line: number
  t_us: number
  depth: number
  thread: number
  function: string | null
  error: string | null
  preview: string | null
  repeats: number
}

export interface Recording {
  id: string
  import_id: string
  language: RecordingLanguage
  command: string
  env_names: string[]
  previews: boolean
  status: RecordingStatus
  exit_code: number | null
  started_at: string
  duration_ms: number | null
  event_count: number
  dropped: number
  note: string | null
  stderr_tail: string | null
  events: RecordedEvent[]
}

/** The body of POST /api/imports/{id}/recordings. */
export interface RecordingRequest {
  command: string
  confirm_runs_code: boolean
  timeout_s: number
  previews: boolean
  env_names: string[]
}

/** The Stage 1 stop, plus what a recording knows. */
export interface RecordedStop extends TourStop {
  duration_us: number | null
  repeats: number
  preview: string | null
}

export interface RecordedTour {
  import_id: string
  recording_id: string
  start: string
  source: 'trace'
  stops: RecordedStop[]
  cut: string | null
}

export interface MissedCall {
  caller: string | null
  caller_name: string
  callee: string | null
  callee_name: string
  file: string
  line: number
  count: number
  from_node_id: string | null
  to_node_id: string | null
  reason: 'no_arrow' | 'not_on_map'
}

export interface Overlay {
  recording_id: string
  used_edges: Record<string, number>
  unused_edges: string[]
  used_nodes: string[]
  missed: MissedCall[]
}
