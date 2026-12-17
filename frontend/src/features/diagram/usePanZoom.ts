/** Drag to move, wheel to zoom. The view is an SVG viewBox, so drawing stays sharp at every size. */
import { type PointerEvent, type RefObject, useCallback, useEffect, useRef, useState } from 'react'

export interface ViewBox {
  x: number
  y: number
  width: number
  height: number
}

const EDGE = 36
const GLIDE_MS = 280
const READABLE = 0.74 // smaller than this, the names cannot be read

/** The same middle, another size. */
const around = (v: ViewBox, width: number, height: number): ViewBox => ({ x: v.x + (v.width - width) / 2, y: v.y + (v.height - height) / 2, width, height })

/** The nearest view with all of these boxes in it. It may step back for that, but never goes closer. */
export function inSight(view: ViewBox, boxes: ViewBox[]): ViewBox {
  if (boxes.length === 0) return view
  const [left, top] = [Math.min(...boxes.map((b) => b.x)) - EDGE, Math.min(...boxes.map((b) => b.y)) - EDGE]
  const [right, bottom] = [Math.max(...boxes.map((b) => b.x + b.width)) + EDGE, Math.max(...boxes.map((b) => b.y + b.height)) + EDGE]
  const grow = Math.max(1, (right - left) / view.width, (bottom - top) / view.height)
  const wide = around(view, view.width * grow, view.height * grow)
  const x = Math.min(left, Math.max(right - wide.width, wide.x))
  const y = Math.min(top, Math.max(bottom - wide.height, wide.y))
  return Math.hypot(x - view.x, y - view.y, wide.width - view.width) < 0.5 ? view : { ...wide, x, y }
}

export function usePanZoom(svg: RefObject<SVGSVGElement | null>, content: { width: number; height: number } | null, reducedMotion = false) {
  const [view, setView] = useState<ViewBox | null>(null)
  /** The person moved it themselves: then a new size of the window keeps what they look at. */
  const moved = useRef(false)
  const glide = useRef(0)
  const now = useRef<ViewBox | null>(null)
  useEffect(() => {
    now.current = view
  })
  const stop = () => cancelAnimationFrame(glide.current)
  useEffect(() => stop, [])

  /** What has to be in sight, also when the window gets another size. */
  const kept = useRef<ViewBox[]>([])

  const fit = useCallback((least = 0) => {
    const element = svg.current
    if (!element || !content) return
    stop()
    moved.current = false
    const { clientWidth, clientHeight } = element
    // Never larger than life: three boxes should not fill the screen.
    const whole = Math.min(1.15, clientWidth / (content.width + EDGE * 2), clientHeight / (content.height + EDGE * 2)) || 1
    const scale = Math.max(least, whole)
    const [width, height] = [clientWidth / scale, clientHeight / scale]
    // When it does not fit, start at the top: that is where the callers are.
    setView(inSight({ x: (content.width - width) / 2, y: content.height + EDGE > height ? -EDGE * 1.6 : (content.height - height) / 2, width, height }, kept.current))
  }, [svg, content])

  useEffect(() => {
    fit(READABLE)
    const element = svg.current
    if (!element) return
    let was = element.clientWidth
    const observer = new ResizeObserver(() => {
      const { clientWidth, clientHeight } = element
      if (!moved.current) fit(READABLE)
      else if (clientWidth && was) {
        const perPixel = (now.current?.width ?? was) / was
        setView((v) => v && inSight(around(v, clientWidth * perPixel, clientHeight * perPixel), kept.current))
      }
      was = clientWidth
    })
    observer.observe(element)
    return () => observer.disconnect()
  }, [fit, svg])

  /** Keeps these boxes in sight: the view moves only when one is not. */
  const keep = useCallback((boxes: ViewBox[]) => {
    kept.current = boxes
    const from = now.current
    if (!from) return
    const to = inSight(from, boxes)
    if (to === from) return
    stop()
    if (reducedMotion) return setView(to)
    const began = performance.now()
    const step = (time: number) => {
      const t = Math.min(1, Math.max(0, (time - began) / GLIDE_MS))
      const way = 1 - (1 - t) ** 3
      const mix = (a: number, b: number) => a + (b - a) * way
      setView({ x: mix(from.x, to.x), y: mix(from.y, to.y), width: mix(from.width, to.width), height: mix(from.height, to.height) })
      if (t < 1) glide.current = requestAnimationFrame(step)
    }
    glide.current = requestAnimationFrame(step)
  }, [reducedMotion])

  const zoom = useCallback((factor: number, at = { x: 0.5, y: 0.5 }) => {
    stop()
    moved.current = true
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
    stop()
    moved.current = true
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

  return { view, zoom, fit, keep, onPointerDown }
}
