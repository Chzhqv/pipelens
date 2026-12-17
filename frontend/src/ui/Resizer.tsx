/** The edge between two panels: drag it, or focus it and use the arrow keys. */
import type { KeyboardEvent, PointerEvent } from 'react'

interface Props {
  name: string
  /** 'column' sits between left and right, 'row' between top and bottom. */
  kind: 'column' | 'row'
  size: number
  min: number
  max: number
  /** -1 when the panel grows as the edge moves left or up. */
  direction: 1 | -1
  onSize: (size: number) => void
}

export function Resizer({ name, kind, size, min, max, direction, onSize }: Props) {
  const clamp = (value: number) => Math.min(max, Math.max(min, Math.round(value)))
  const down = (event: PointerEvent<HTMLDivElement>) => {
    const element = event.currentTarget
    element.setPointerCapture(event.pointerId)
    const from = kind === 'column' ? event.clientX : event.clientY
    const move = (e: globalThis.PointerEvent) => onSize(clamp(size + ((kind === 'column' ? e.clientX : e.clientY) - from) * direction))
    const up = () => {
      element.removeEventListener('pointermove', move)
      element.removeEventListener('pointerup', up)
      element.removeEventListener('pointercancel', up)
    }
    element.addEventListener('pointermove', move)
    element.addEventListener('pointerup', up)
    element.addEventListener('pointercancel', up)
  }
  const key = (event: KeyboardEvent) => {
    const by = { ArrowLeft: -16, ArrowUp: -16, ArrowRight: 16, ArrowDown: 16 }[event.key]
    if (!by) return
    event.preventDefault()
    onSize(clamp(size + by * direction))
  }
  return (
    <div
      className={`resizer is-${kind}`} role="separator" tabIndex={0} aria-label={name} aria-orientation={kind === 'column' ? 'vertical' : 'horizontal'}
      aria-valuenow={size} aria-valuemin={min} aria-valuemax={max} onPointerDown={down} onKeyDown={key}
    />
  )
}
