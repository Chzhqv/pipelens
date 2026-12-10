/**
 * A recorded run (plans "walkthrough stage 2", sections 2, 5 and 6, and "stage 4", section 3),
 * generated from schema/recording.schema.json. Every name the Stage 4 API adds is in this file
 * and in api/recordings.ts, so the rest of the UI does not depend on how it is spelled.
 */
import type { Recording as GeneratedRecording, RecordedStop as GeneratedStop } from '../flow/types.gen'

export type { MissedCall, Overlay, RecordedEvent, RecordedTour } from '../flow/types.gen'

/** What "Record a run" can run: Python, Node (TypeScript and JavaScript) or Rust (a debug build). */
export type RecordLanguage = 'python' | 'node' | 'rust'

export const RECORD_LANGUAGES: RecordLanguage[] = ['python', 'node', 'rust']

export const RECORD_LANGUAGE_NAMES: Record<RecordLanguage, string> = {
  python: 'Python',
  node: 'Node (TypeScript, JavaScript)',
  rust: 'Rust',
}

/** Statuses of a recording; a Rust recording first builds the project. */
export type RecordingStatus = GeneratedRecording['status'] | 'building' | 'build_failed'

/** A recording as the API sends it. The Stage 4 fields are optional: an older backend has none. */
export type Recording = Omit<GeneratedRecording, 'status'> & {
  status: RecordingStatus
  /** The end of the masked build output (Rust). */
  build_log_tail?: string | null
}

/** A recorded stop; `thread` is set (and not 0) when the call ran off the main thread. */
export type RecordedStop = GeneratedStop & { thread?: number | null }

/** The body of POST /api/imports/{id}/recordings. */
export interface RecordingRequest {
  /** Python and Node: the command as typed. Rust: the program's arguments. */
  command: string
  /** Must be true: the user ticked the warning. */
  confirm_runs_code: boolean
  /** 5 to 600. */
  timeout_s: number
  previews: boolean
  /** Names only; the values are taken from the server's environment and never stored. */
  env_names: string[]
  /** Which language to record; sent when the map has more than one, or it is not Python. */
  language?: RecordLanguage
  /** Rust: extra `cargo build` arguments, one word each. */
  build_args?: string[]
  /** Rust: 5 to 1800. */
  build_time_limit_s?: number
  /** Rust: let cargo download dependencies (`--offline` otherwise). */
  allow_network?: boolean
  /** Rust: which binary, when the package has several. */
  bin?: string
}

/** A recording that is building or running: polled, can be stopped, not playable yet. */
export const isActive = (status: RecordingStatus) => status === 'running' || status === 'building'
