/** The run over time. Two canvases: the calls, drawn when the view changes, and the present moment, drawn on every tick. */
import { type KeyboardEvent, type PointerEvent, useEffect, useMemo, useRef, useState } from 'react'
import { clock, stepBy, useRun } from '../../model/run'
import type { Span } from '../../model/script'
import { useWorkspace } from '../../model/workspace'
import { duration, plural } from '../../shared/format'
import { drawNow, drawSpans, momentIn, moved, ROW, RULER, runningAt, spanAt, timeOf, type Window, zoomed } from './flame'

interface Hover {
  x: number
  span: Span | null
}

export function Flame() {
  const graph = useWorkspace((s) => s.graph)!
  const target = useWorkspace((s) => s.target)
  const script = useRun((s) => s.script)!
  const live = useRun((s) => s.live)
  const base = useRef<HTMLCanvasElement>(null)
  const top = useRef<HTMLCanvasElement>(null)
  const [size, setSize] = useState({ width: 0, height: 0 })
  const [zoom, setZoom] = useState<Window | null>(null)
  const [scroll, setScroll] = useState(0)
  const [hover, setHover] = useState<Hover | null>(null)
  const view = useMemo(() => zoom ?? { from: 0, to: script.duration }, [zoom, script])
  const lowest = Math.max(0, script.depth * ROW + RULER - size.height + 4)
  const offset = Math.min(scroll, lowest)
  const selected = target.kind === 'function' ? target.index : -1

  useEffect(() => {
    const element = base.current!
    const observer = new ResizeObserver(() => setSize({ width: element.clientWidth, height: element.clientHeight }))
    observer.observe(element)
    return () => observer.disconnect()
  }, [])

  useEffect(() => {
    for (const canvas of [base.current!, top.current!]) {
      const ratio = window.devicePixelRatio || 1
      canvas.width = Math.round(size.width * ratio)
      canvas.height = Math.round(size.height * ratio)
      canvas.getContext('2d')?.setTransform(ratio, 0, 0, ratio, 0, 0)
    }
  }, [size])

  useEffect(() => {
    const context = base.current!.getContext('2d')
    if (!context || !size.width) return
    const draw = () => drawSpans(context, size, graph, script, view, offset, selected)
    draw()
    void document.fonts?.ready.then(draw)
  }, [size, graph, script, view, offset, selected])

  useEffect(() => {
    const context = top.current!.getContext('2d')
    if (!context || !size.width) return
    const draw = (time: number) => drawNow(context, size, runningAt(script, time), view, offset, time, hover?.x ?? null)
    draw(clock.time)
    return clock.subscribe((time, playing) => {
      draw(time)
      // While playing, a zoomed view turns the page when the present moment leaves it.
      if (playing && zoom && (time > zoom.to || time < zoom.from)) setZoom(moved(zoom, time - zoom.from - (zoom.to - zoom.from) * 0.08, script.duration))
    })
  }, [size, script, view, offset, hover, zoom])

  // The wheel must not scroll the page, so the listener cannot be a passive one.
  useEffect(() => {
    const element = top.current!
    const wheel = (event: WheelEvent) => {
      event.preventDefault()
      if (event.shiftKey || Math.abs(event.deltaX) > Math.abs(event.deltaY)) {
        setZoom(moved(view, (((event.deltaX || event.deltaY) / size.width) * (view.to - view.from)), script.duration))
      } else if (event.altKey && lowest > 0) {
        setScroll(Math.min(lowest, Math.max(0, offset + event.deltaY)))
      } else {
        const next = zoomed(view, timeOf(event.offsetX, view, size.width), event.deltaY > 0 ? 1.18 : 0.85, script.duration)
        setZoom(next.to - next.from >= script.duration - 1 ? null : next)
      }
    }
    element.addEventListener('wheel', wheel, { passive: false })
    return () => element.removeEventListener('wheel', wheel)
  }, [view, size, script, lowest, offset])

  const find = (event: PointerEvent<HTMLCanvasElement>): Hover => {
    const { offsetX: x, offsetY: y } = event.nativeEvent
    const depth = Math.floor((y - RULER + offset) / ROW)
    const slack = ((view.to - view.from) / Math.max(1, size.width)) * 4
    return { x, span: y < RULER ? null : spanAt(script, timeOf(x, view, size.width), depth, slack) }
  }
  const onDown = (event: PointerEvent<HTMLCanvasElement>) => {
    event.currentTarget.setPointerCapture(event.pointerId)
    const { x, span } = find(event)
    clock.pause()
    const time = timeOf(x, view, size.width)
    clock.seek(span ? momentIn(span, time) : time)
    if (span) useWorkspace.getState().look({ kind: 'function', index: span.node })
  }
  const onMove = (event: PointerEvent<HTMLCanvasElement>) => {
    if (event.buttons === 1) clock.seek(timeOf(event.nativeEvent.offsetX, view, size.width))
    setHover(find(event))
  }
  const onKeyDown = (event: KeyboardEvent) => {
    if (event.key === 'ArrowRight') stepBy(1)
    else if (event.key === 'ArrowLeft') stepBy(-1)
    else if (event.key === 'Home') clock.seek(0)
    else if (event.key === 'End') clock.seek(script.duration)
    else return
    event.preventDefault()
    event.stopPropagation()
  }

  const calls = script.spans.length
  const step = useRun((s) => s.step)
  const now = script.steps[step]
  return (
    <div className="flame" aria-busy={live}>
      <canvas ref={base} aria-hidden="true" />
      <canvas
        ref={top} tabIndex={0} role="slider" aria-label="Moment of the run. Left and right go from call to call." aria-valuemin={0} aria-valuemax={script.steps.length}
        aria-valuenow={step + 1} aria-valuetext={`Step ${step + 1} of ${script.steps.length}${now ? `, ${graph.functions[now.node].name}` : ''}`}
        onPointerDown={onDown} onPointerMove={onMove} onPointerLeave={() => setHover(null)} onKeyDown={onKeyDown}
      />
      {hover?.span && (
        <div className="flame-tip" style={hover.x > size.width / 2 ? { right: size.width - hover.x + 12 } : { left: hover.x + 12 }}>
          <strong>{graph.functions[hover.span.node].name}</strong>
          <span>
            {hover.span.us !== null ? `${duration(hover.span.us)} with the calls inside` : plural(calls, 'call') + ' in this trace'}
            {hover.span.failed && `, ended with ${script.steps.find((s) => s.kind === 'error' && s.at === hover.span!.end)?.note ?? 'an error'}`}
          </span>
          <span>{graph.files[graph.functions[hover.span.node].file].path}</span>
        </div>
      )}
    </div>
  )
}
