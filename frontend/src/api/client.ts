// Small REST client. All requests go through the Vite proxy (/api → backend).

export interface Health {
  status: string
  version: string
  schema_version: number
}

export async function getJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, init)
  if (!res.ok) throw new Error(`${init?.method ?? 'GET'} /api${path} → ${res.status}`)
  return (await res.json()) as T
}

export const getHealth = () => getJson<Health>('/health')
