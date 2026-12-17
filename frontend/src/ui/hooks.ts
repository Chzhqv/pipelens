/** Small hooks any component may use. */
import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react'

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
      const kept = localStorage.getItem(name)
      return kept && Number.isFinite(Number(kept)) ? Number(kept) : initial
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

/** Some people press keys by accident, or speak to their computer: single keys can be turned off in the help. */
export const SINGLE_KEYS = 'single-keys'
const singleKeysOff = () => {
  try {
    return localStorage.getItem(`pipelens.${SINGLE_KEYS}`) === '0'
  } catch {
    return false
  }
}

const typing = (element: EventTarget | null) => element instanceof HTMLElement && (element.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(element.tagName))

/** A dialog or an open menu takes the keys: Escape closes it, and does nothing else. */
function covered(): boolean {
  try {
    return document.querySelector('dialog[open], [popover]:popover-open') !== null
  } catch {
    return document.querySelector('dialog[open]') !== null // a browser without popovers
  }
}

/** Pinching, or Ctrl and the wheel, zooms what is drawn here and never the page around it. Give the result to the element. */
export function useNoPageZoom(on: boolean) {
  const element = useRef<HTMLElement>(null)
  useEffect(() => {
    const { current } = element
    if (!on || !current) return
    const hold = (event: WheelEvent) => {
      if (event.ctrlKey) event.preventDefault()
    }
    current.addEventListener('wheel', hold, { passive: false })
    return () => current.removeEventListener('wheel', hold)
  }, [on])
  return element
}

/** Keys that work anywhere on the page, but not while typing or while a dialog or a menu is open. "mod+k" is Ctrl+K or Cmd+K. */
export function useKeys(keys: Record<string, () => void>) {
  const latest = useRef(keys)
  useEffect(() => {
    latest.current = keys
  })
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      const mod = event.ctrlKey || event.metaKey
      const act = latest.current[(mod ? 'mod+' : '') + (event.key === ' ' ? 'Space' : event.key)]
      if (!act || event.altKey || event.defaultPrevented || (!mod && typing(event.target)) || covered()) return
      if (!mod && event.key.length === 1 && singleKeysOff()) return
      // Space on a focused button presses that button.
      if (event.key === ' ' && event.target instanceof HTMLButtonElement) return
      event.preventDefault()
      act()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
}
