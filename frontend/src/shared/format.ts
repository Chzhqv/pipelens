/** How numbers, times and names are written, in one place. */

export const plural = (count: number, word: string, many = `${word}s`) => `${count.toLocaleString('en')} ${count === 1 ? word : many}`

/** 850 → "850 µs", 12_345 → "12 ms", 2_400_000 → "2.4 s". */
export function duration(us: number): string {
  if (us < 1000) return `${Math.round(us)} µs`
  if (us < 10_000) return `${(us / 1000).toFixed(1).replace(/\.0$/, '')} ms`
  if (us < 1_000_000) return `${Math.round(us / 1000)} ms`
  return `${(us / 1_000_000).toFixed(1).replace(/\.0$/, '')} s`
}

export function ago(iso: string | null, now = Date.now()): string {
  const then = iso ? Date.parse(iso) : Number.NaN
  if (Number.isNaN(then)) return ''
  const minutes = Math.max(0, Math.round((now - then) / 60_000))
  if (minutes < 1) return 'just now'
  if (minutes < 60) return `${minutes} min ago`
  if (minutes < 60 * 24) return `${Math.round(minutes / 60)} h ago`
  if (minutes < 60 * 24 * 30) return plural(Math.round(minutes / 1440), 'day') + ' ago'
  return new Date(then).toLocaleDateString('en', { day: 'numeric', month: 'short', year: 'numeric' })
}

/** "src/board/store.ts" → ["src/board/", "store.ts"]. */
export function splitPath(path: string): [string, string] {
  const at = path.lastIndexOf('/') + 1
  return [path.slice(0, at), path.slice(at)]
}

export const LANGUAGE_NAMES: Record<string, string> = { python: 'Python', typescript: 'TypeScript', javascript: 'JavaScript', rust: 'Rust', node: 'Node' }
export const languageName = (id: string) => LANGUAGE_NAMES[id] ?? id
