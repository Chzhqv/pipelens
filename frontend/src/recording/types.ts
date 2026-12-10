/** A recorded run (plan "walkthrough stage 2", sections 2, 5 and 6), generated from schema/recording.schema.json. */
import type { Recording } from '../flow/types.gen'

export type { MissedCall, Overlay, RecordedEvent, RecordedStop, RecordedTour, Recording } from '../flow/types.gen'
export type RecordingStatus = Recording['status']

/** The body of POST /api/imports/{id}/recordings (plan section 4). */
export interface RecordingRequest {
  command: string
  /** Must be true: the user ticked the warning. */
  confirm_runs_code: boolean
  /** 5 to 600. */
  timeout_s: number
  previews: boolean
  /** Names only; the values are taken from the server's environment and never stored. */
  env_names: string[]
}
