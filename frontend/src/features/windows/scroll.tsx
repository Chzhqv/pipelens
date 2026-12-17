/**
 * A few lines of a function, and all of it once the wheel turns over them. The window keeps its size then: the code
 * moves, and nothing else.
 */
import { type ReactNode, useLayoutEffect, useRef, useState } from 'react'

/** What the wheel asks of a piece of code. The event goes out from the piece itself, so the stage needs no list of them. */
const SCROLL = 'scroll-code'

/** Passes a turn of the wheel on to a piece of code. */
export function scrollCode(code: HTMLElement, event: WheelEvent) {
  if (code.dataset.scroll !== undefined) return // it is open: the browser scrolls it
  event.preventDefault()
  code.dispatchEvent(new CustomEvent(SCROLL, { detail: event.deltaY }))
}

interface Props {
  /** The call it is about. Another one, and the few lines are back. */
  about: string
  /** The few lines, by number. */
  rows: number[]
  first: number
  last: number
  changed: () => void
  children: (rows: number[]) => ReactNode
}

export function ScrolledCode({ about, rows, first, last, changed, children }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const [open, setOpen] = useState<{ about: string; width: number; height: number; by: number } | null>(null)
  const size = open?.about === about ? open : null
  const all = rows.length > last - first
  const top = rows[0]

  useLayoutEffect(() => {
    const element = box.current!
    const start = (event: Event) => {
      const { offsetWidth: width, offsetHeight: height } = element
      setOpen({ about, width, height, by: (event as CustomEvent<number>).detail })
    }
    if (!all) element.addEventListener(SCROLL, start)
    return () => element.removeEventListener(SCROLL, start)
  }, [about, all])
  // It begins where the few lines were.
  useLayoutEffect(() => {
    const element = box.current!
    if (!size) return
    const row = element.querySelector<HTMLElement>(`[data-row="${top}"]`)
    element.scrollTop = (row?.offsetTop ?? 0) - element.offsetTop + size.by
  }, [size, top])

  return (
    <div ref={box} data-code data-scroll={size ? '' : undefined} className="window-code" style={size ? { width: size.width, height: size.height } : undefined} onScroll={changed}>
      {children(size ? Array.from({ length: last - first + 1 }, (_, i) => first + i) : rows)}
    </div>
  )
}
