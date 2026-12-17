/**
 * The wheel over a window. It belongs to the window: code scrolls, and what is below keeps its size. Only a window that
 * is part of a box, and a movement that began on the stage, go on to the view below.
 */

/** Between two turns of one movement there is less time than this. */
const ONE_MOVEMENT_MS = 220

/** Listens on the stage that holds `layer`. `scroll` gets what a window may use itself. Returns how to stop. */
export function guardWheel(layer: HTMLElement, scroll: (code: HTMLElement, event: WheelEvent) => void): () => void {
  const stage = layer.parentElement!
  let before = -Infinity
  let onStage = false
  const wheel = (event: WheelEvent) => {
    const window_ = (event.target as Element).closest?.<HTMLElement>('[data-window]') ?? null
    const own = window_ !== null && window_.dataset.docked === undefined
    if (event.timeStamp - before > ONE_MOVEMENT_MS) onStage = !own
    before = event.timeStamp
    if (!window_) return // the view below hears it itself
    if (own && !onStage) {
      const code = (event.target as Element).closest<HTMLElement>('[data-code]')
      if (code && !event.ctrlKey) scroll(code, event)
      else event.preventDefault()
      return
    }
    event.preventDefault()
    const below = document.elementsFromPoint(event.clientX, event.clientY).find((element) => !layer.contains(element))
    below?.dispatchEvent(new WheelEvent('wheel', event))
  }
  stage.addEventListener('wheel', wheel, { passive: false, capture: true })
  return () => stage.removeEventListener('wheel', wheel, { capture: true })
}
