/**
 * A recorded run (plans "walkthrough stage 2", sections 2, 5 and 6, and "stage 4", section 3),
 * generated from schema/recording.schema.json. Every name the Stage 4 API adds is in this file
 * and in api/recordings.ts, so the rest of the UI does not depend on how it is spelled.
 */
import type { Recording } from '../flow/types.gen'

export type { MissedCall, Overlay, RecordedEvent, RecordedStop, RecordedTour, Recording, RustBuild } from '../flow/types.gen'

/** What "Record a run" can run: Python, Node (TypeScript and JavaScript) or Rust (a debug build). */
export type RecordLanguage = 'python' | 'node' | 'rust'

export const RECORD_LANGUAGES: RecordLanguage[] = ['python', 'node', 'rust']

export const RECORD_LANGUAGE_NAMES: Record<RecordLanguage, string> = {
  python: 'Python',
  node: 'Node (TypeScript, JavaScript)',
  rust: 'Rust',
}

/** Statuses of a recording; a Rust recording first builds the project (`building`, `build_failed`). */
export type RecordingStatus = Recording['status']

/** How a recording's language is named in the list ("node" in new recordings, the other two in old files). */
export const RECORDING_LANGUAGE_NAMES: Record<Recording['language'], string> = {
  python: 'Python',
  node: 'Node',
  typescript: 'TypeScript',
  javascript: 'JavaScript',
  rust: 'Rust',
}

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
  /** Which language to record: required when the map has more than one; sent for every language but Python. */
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

/**
 * The backend's refusal when a Rust package has several programs and none was chosen:
 * "The package has several programs (a, b). Choose one with 'bin'." → ["a", "b"]; null for any other text.
 * The import view does not list them, so this is how the dialog learns there is a choice.
 */
export function binsFromRefusal(text: string | null): string[] | null {
  const found = text && /has several programs \(([^)]*)\)/.exec(text)
  return found ? found[1].split(',').map((name) => name.trim()).filter(Boolean) : null
}

/** A recording that is building or running: polled, can be stopped, not playable yet. */
export const isActive = (status: RecordingStatus) => status === 'running' || status === 'building'
