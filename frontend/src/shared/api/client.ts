// Small REST client. All requests go through the Vite proxy (/api → backend).

export interface Health {
  status: string
  version: string
  schema_version: number
}

/**
 * A request that did not work. `status` is 0 when there was no answer at all.
 * `body` is the error body: parsed JSON if it was JSON, otherwise the raw text.
 */
export class ApiError extends Error {
  readonly status: number
  readonly body: unknown

  constructor(message: string, status: number, body: unknown) {
    super(message)
    this.status = status
    this.body = body
  }
}

function parseBody(text: string): unknown {
  try {
    return JSON.parse(text)
  } catch {
    return text
  }
}

export async function getJson<T>(path: string, init?: RequestInit): Promise<T> {
  const what = `${init?.method ?? 'GET'} /api${path}`
  const res = await fetch(`/api${path}`, init).catch(() => {
    throw new ApiError(`${what} → no answer`, 0, null)
  })
  // 202 and 204 answers may have no body.
  const text = await res.text()
  if (!res.ok) throw new ApiError(`${what} → ${res.status}`, res.status, parseBody(text))
  return (text ? JSON.parse(text) : undefined) as T
}

export function sendJson<T>(method: 'POST' | 'PUT' | 'DELETE', path: string, body?: unknown): Promise<T> {
  return getJson<T>(path, {
    method,
    headers: body === undefined ? undefined : { 'content-type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
}

export const getHealth = () => getJson<Health>('/health')

/** Asks again when the server did not answer or failed inside; a refusal is an answer. For questions that are asked all the time. */
export async function patiently<T>(ask: () => Promise<T>, tries = 4, pause = 250): Promise<T> {
  for (let left = tries; ; left--, pause *= 2) {
    try {
      return await ask()
    } catch (error) {
      const passing = error instanceof ApiError && (error.status === 0 || error.status >= 500)
      if (!passing || left <= 1) throw error
      await new Promise((done) => setTimeout(done, pause))
    }
  }
}
