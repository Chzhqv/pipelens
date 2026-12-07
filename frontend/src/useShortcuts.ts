/** Ctrl/Cmd+Z undoes, Ctrl/Cmd+Shift+Z or Ctrl+Y redoes. Text boxes keep their own undo. */
import { useEffect } from 'react'
import { useFlowStore } from './store/flowStore'

const isTyping = (target: EventTarget | null) =>
  target instanceof HTMLElement && ['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName)

function onKeyDown(event: KeyboardEvent) {
  if (!(event.ctrlKey || event.metaKey) || isTyping(event.target)) return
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
