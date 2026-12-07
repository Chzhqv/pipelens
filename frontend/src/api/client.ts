// Small REST client. All requests go through the Vite proxy (/api → backend).

export interface Health {
  status: string
  version: string
  schema_version: number
}

/** A non-2xx answer. `body` is the parsed JSON error body, if there was one. */
export class ApiError extends Error {
  readonly status: number
  readonly body: unknown

  constructor(message: string, status: number, body: unknown) {
    super(message)
    this.status = status
    this.body = body
  }
}

export async function getJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, init)
  if (!res.ok) {
    const body: unknown = await res.json().catch(() => null)
    throw new ApiError(`${init?.method ?? 'GET'} /api${path} → ${res.status}`, res.status, body)
  }
  // 202 and 204 answers may have no body.
  const text = await res.text()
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
