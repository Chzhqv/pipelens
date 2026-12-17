/** The windows as the page has them. The only place that reads their sizes. */

export interface Pane {
  element: HTMLElement
  box: number
  /** The function it points at, -1 for a list. */
  node: number
  /** How much it matters: when there is no room, the lowest gives way. */
  rank: number
  /** It stands inside its box and grows with it. */
  docked: boolean
  width: number
  height: number
  /** Offset from what it goes along with. */
  x: number
  y: number
  /** Where it glides from. */
  fromX: number
  fromY: number
  placed: boolean
  hidden: boolean
  /** A call in this window, and the start of what it calls: offsets inside their windows. */
  ends: Map<string, { x: number; y: number }>
}

export const keyOf = (pane: Pane) => pane.element.dataset.window!

/** In a narrow stage a window may be higher than its place, and scrolls: a line then ends at its edge. */
function inWindow(element: HTMLElement, y: number): number {
  return element.scrollHeight > element.clientHeight ? Math.max(4, Math.min(element.clientHeight - 4, y - element.scrollTop)) : y
}

/** A call that is scrolled out of sight stays at the edge of its piece of code. */
function bottomOf(end: HTMLElement): number {
  const bottom = end.offsetTop + end.offsetHeight
  const scroller = end.closest<HTMLElement>('[data-scroll]')
  if (!scroller) return bottom
  return Math.max(scroller.offsetTop + 4, Math.min(scroller.offsetTop + scroller.clientHeight, bottom - scroller.scrollTop))
}

export function readPanes(layer: HTMLElement, known: Pane[]): Pane[] {
  const before = new Map(known.map((pane) => [keyOf(pane), pane]))
  return [...layer.querySelectorAll<HTMLElement>('[data-window]')].map((element) => {
    const { dataset } = element
    const old = before.get(dataset.window!)
    const ends = new Map<string, { x: number; y: number }>()
    for (const end of element.querySelectorAll<HTMLElement>('[data-call], [data-frame]')) {
      if (end.checkVisibility?.() === false) continue // an older call that is not shown: no line leads from it
      if (end.dataset.call) ends.set(`call ${end.dataset.call}`, { x: end.offsetLeft, y: inWindow(element, bottomOf(end)) })
      else ends.set(`frame ${end.dataset.frame}`, { x: end.offsetLeft, y: inWindow(element, end.offsetTop + end.offsetHeight / 2) })
    }
    return {
      element, ends, box: Number(dataset.box), node: Number(dataset.node ?? -1), rank: Number(dataset.rank), docked: dataset.docked !== undefined,
      width: element.offsetWidth, height: element.offsetHeight, hidden: false,
      x: old?.x ?? 0, y: old?.y ?? 0, fromX: old?.fromX ?? 0, fromY: old?.fromY ?? 0, placed: old?.placed ?? false,
    }
  })
}
