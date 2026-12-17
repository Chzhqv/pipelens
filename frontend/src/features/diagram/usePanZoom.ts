/** Drag to move, wheel to zoom. The view is an SVG viewBox, so drawing stays sharp at every size. */
import { type PointerEvent, type RefObject, useCallback, useEffect, useState } from 'react'

export interface ViewBox {
  x: number
  y: number
  width: number
  height: number
}

const EDGE = 36
const READABLE = 0.74 // smaller than this, the names cannot be read

export function usePanZoom(svg: RefObject<SVGSVGElement | null>, content: { width: number; height: number } | null) {
  const [view, setView] = useState<ViewBox | null>(null)

  const fit = useCallback((least = 0) => {
    const element = svg.current
    if (!element || !content) return
    const { clientWidth, clientHeight } = element
    // Never larger than life: three boxes should not fill the screen.
    const whole = Math.min(1.15, clientWidth / (content.width + EDGE * 2), clientHeight / (content.height + EDGE * 2)) || 1
    const scale = Math.max(least, whole)
    const [width, height] = [clientWidth / scale, clientHeight / scale]
    // When it does not fit, start at the top: that is where the callers are.
    setView({ x: (content.width - width) / 2, y: content.height + EDGE > height ? -EDGE * 1.6 : (content.height - height) / 2, width, height })
  }, [svg, content])

  useEffect(() => {
    const start = () => fit(READABLE)
    start()
    if (!svg.current) return
    const observer = new ResizeObserver(start)
    observer.observe(svg.current)
    return () => observer.disconnect()
  }, [fit, svg])

  const zoom = useCallback((factor: number, at = { x: 0.5, y: 0.5 }) => {
    setView((v) => {
      if (!v) return v
      const [width, height] = [v.width * factor, v.height * factor]
      if (width < 160 || width > 12_000) return v
      return { x: v.x + (v.width - width) * at.x, y: v.y + (v.height - height) * at.y, width, height }
    })
  }, [])

  useEffect(() => {
    const element = svg.current
    if (!element) return
    const wheel = (event: WheelEvent) => {
      event.preventDefault()
      const box = element.getBoundingClientRect()
      zoom(event.deltaY > 0 ? 1.12 : 0.89, { x: (event.clientX - box.left) / box.width, y: (event.clientY - box.top) / box.height })
    }
    element.addEventListener('wheel', wheel, { passive: false })
    return () => element.removeEventListener('wheel', wheel)
  }, [svg, zoom, content])

  const onPointerDown = (event: PointerEvent<SVGSVGElement>) => {
    if (event.target !== event.currentTarget || !view) return // boxes and arrows take their own clicks
    const element = event.currentTarget
    element.setPointerCapture(event.pointerId)
    const start = { x: event.clientX, y: event.clientY }
    const scale = view.width / element.clientWidth
    const move = (e: globalThis.PointerEvent) => setView({ ...view, x: view.x - (e.clientX - start.x) * scale, y: view.y - (e.clientY - start.y) * scale })
    const up = () => {
      element.removeEventListener('pointermove', move)
      element.removeEventListener('pointerup', up)
      element.removeEventListener('pointercancel', up)
    }
    element.addEventListener('pointermove', move)
    element.addEventListener('pointerup', up)
    element.addEventListener('pointercancel', up)
  }

  return { view, zoom, fit, onPointerDown }
}
