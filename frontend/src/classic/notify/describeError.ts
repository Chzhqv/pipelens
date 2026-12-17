/** Turn any failure into one sentence a person can act on. */
import { ApiError } from '../../shared/api/client'
import type { FlowError } from '../../shared/api/types.gen'

export const UNREACHABLE = 'Cannot reach the backend. Is it running?'

/** True when nothing answered: no network, or the Vite proxy found no backend. */
export function isUnreachable(error: unknown): boolean {
  if (!(error instanceof ApiError)) return false
  if ([0, 502, 503, 504].includes(error.status)) return true
  return error.status === 500 && !error.body
}

/** The FlowError list of a 422 answer, if that is what this is. */
export function flowErrors(error: unknown): FlowError[] | undefined {
  if (!(error instanceof ApiError)) return undefined
  const errors = (error.body as { errors?: FlowError[] } | null)?.errors
  return Array.isArray(errors) ? errors : undefined
}

/** FastAPI sends `{detail: "..."}` or `{detail: [{loc, msg}]}`. */
function detailText(body: unknown): string | undefined {
  const detail = (body as { detail?: unknown } | null)?.detail
  if (typeof detail === 'string') return detail
  if (!Array.isArray(detail)) return undefined
  return (detail as { loc?: unknown[]; msg: string }[])
    .map((d) => [d.loc?.slice(1).join('.'), d.msg].filter(Boolean).join(': '))
    .join('; ')
}

export function describeError(error: unknown): string {
  if (!(error instanceof ApiError)) return error instanceof Error ? error.message : String(error)
  if (isUnreachable(error)) return UNREACHABLE
  if (error.status === 401) {
    return 'The backend refused the token. Start the backend first, then restart `npm run dev`.'
  }
  const errors = flowErrors(error)
  if (errors) return errors.map((e) => e.message).join(' ')
  const detail = detailText(error.body)
  if (detail) return detail
  if (error.status >= 500) return 'The backend had an internal error. Its terminal has the details.'
  return `The backend answered ${error.status}.`
}
