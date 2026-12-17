/**
 * Ctrl/Cmd+Z undoes, Ctrl/Cmd+Shift+Z or Ctrl+Y redoes. Text boxes keep their own undo.
 * While a walkthrough is open: Space plays or pauses, ← and → step, Esc closes it.
 */
import { useEffect } from 'react'
import { useFlowStore } from './store/flowStore'
import { useTourStore } from './tour/tourStore'

const isTyping = (target: EventTarget | null) =>
  target instanceof HTMLElement &&
  (['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName) || target.isContentEditable)

function onTourKey(event: KeyboardEvent): boolean {
  const tour = useTourStore.getState()
  if (!tour.open || event.ctrlKey || event.metaKey || event.altKey) return false
  if (event.key === 'Escape') tour.close()
  else if (!tour.tour) return false
  else if (event.key === ' ') tour.toggle()
  else if (event.key === 'ArrowLeft') tour.back()
  else if (event.key === 'ArrowRight') tour.next()
  else return false
  return true
}

function onKeyDown(event: KeyboardEvent) {
  if (isTyping(event.target)) return
  if (onTourKey(event)) return event.preventDefault()
  if (!(event.ctrlKey || event.metaKey)) return
  const key = event.key.toLowerCase()
  const { undo, redo } = useFlowStore.getState()
  if (key === 'z') (event.shiftKey ? redo : undo)()
  else if (key === 'y') redo()
  else return
  event.preventDefault()
}

export function useShortcuts() {
  useEffect(() => {
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [])
}
