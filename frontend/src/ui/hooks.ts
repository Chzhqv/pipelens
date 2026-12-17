/** Small hooks any component may use. */
import { useCallback, useState, useSyncExternalStore } from 'react'

/** Follows a media query live: a person may change the setting while the page is open. */
export function useMedia(query: string): boolean {
  const subscribe = useCallback((tell: () => void) => {
    const media = window.matchMedia?.(query)
    media?.addEventListener('change', tell)
    return () => media?.removeEventListener('change', tell)
  }, [query])
  return useSyncExternalStore(subscribe, () => window.matchMedia?.(query).matches ?? false)
}

export const useReducedMotion = () => useMedia('(prefers-reduced-motion: reduce)')

/** A number this browser remembers, such as a panel's width. */
export function useRemembered(key: string, initial: number): [number, (value: number) => void] {
  const name = `pipelens.${key}`
  const [value, setValue] = useState(() => {
    try {
      return Number(localStorage.getItem(name)) || initial
    } catch {
      return initial
    }
  })
  const change = (next: number) => {
    setValue(next)
    try {
      localStorage.setItem(name, `${next}`)
    } catch {
      // Storage is off: the size holds until the page is closed.
    }
  }
  return [value, change]
}
