/** A long list that draws only the rows in view. All rows have the same height. */
import { type HTMLAttributes, type ReactNode, useLayoutEffect, useRef, useState } from 'react'

interface Props extends Omit<HTMLAttributes<HTMLDivElement>, 'children'> {
  count: number
  rowHeight: number
  /** A row to keep in view when it changes. */
  reveal?: number
  children: (index: number, style: { top: number; height: number }) => ReactNode
}

const SPARE = 6

export function VirtualList({ count, rowHeight, reveal = -1, className = '', children, ...rest }: Props) {
  const box = useRef<HTMLDivElement>(null)
  const [view, setView] = useState({ top: 0, height: 600 })

  useLayoutEffect(() => {
    const element = box.current!
    const measure = () => setView((v) => (v.height === element.clientHeight ? v : { ...v, height: element.clientHeight || 600 }))
    const observer = new ResizeObserver(measure)
    observer.observe(element)
    measure()
    return () => observer.disconnect()
  }, [])

  useLayoutEffect(() => {
    const element = box.current!
    if (reveal < 0) return
    const top = reveal * rowHeight
    if (top < element.scrollTop) element.scrollTop = top - rowHeight * 2
    else if (top + rowHeight > element.scrollTop + element.clientHeight) element.scrollTop = top - element.clientHeight / 2
  }, [reveal, rowHeight])

  const first = Math.max(0, Math.floor(view.top / rowHeight) - SPARE)
  const last = Math.min(count, Math.ceil((view.top + view.height) / rowHeight) + SPARE)
  const rows: ReactNode[] = []
  for (let i = first; i < last; i++) rows.push(children(i, { top: i * rowHeight, height: rowHeight }))
  return (
    <div {...rest} ref={box} className={`virtual ${className}`} onScroll={(event) => setView({ top: event.currentTarget.scrollTop, height: event.currentTarget.clientHeight || 600 })}>
      <div role="presentation" style={{ height: count * rowHeight }}>{rows}</div>
    </div>
  )
}
