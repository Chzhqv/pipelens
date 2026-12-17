/** The flame chart's drawing and arithmetic, without React: time runs to the right, calls inside calls go down. */
import type { Graph } from '../../model/graph'
import { shortName } from '../../model/graph'
import type { RunScript, Span } from '../../model/script'
import { cssColor, partTint } from '../../shared/palette'

export const ROW = 18
export const RULER = 18
const GAP = 1
const SMALLEST = 0.6 // pixels: narrower calls are drawn this wide, one per pixel

export interface Window {
  /** Stage time at the left and the right edge. */
  from: number
  to: number
}

export const xOf = (time: number, view: Window, width: number) => ((time - view.from) / (view.to - view.from)) * width
export const timeOf = (x: number, view: Window, width: number) => view.from + (x / width) * (view.to - view.from)

/** Zooms around the time under the pointer, and never leaves the run. */
export function zoomed(view: Window, around: number, factor: number, duration: number): Window {
  const length = Math.min(duration, Math.max(400, (view.to - view.from) * factor))
  const from = Math.min(duration - length, Math.max(0, around - ((around - view.from) / (view.to - view.from)) * length))
  return { from, to: from + length }
}

export function moved(view: Window, by: number, duration: number): Window {
  const length = view.to - view.from
  const from = Math.min(duration - length, Math.max(0, view.from + by))
  return { from, to: from + length }
}

const colors = (graph: Graph) => graph.parts.map((part, i) => [cssColor(partTint(i, part.kind), 0.3), cssColor(partTint(i, part.kind), 0.75)])

export function drawSpans(context: CanvasRenderingContext2D, size: { width: number; height: number }, graph: Graph, script: RunScript, view: Window, scroll: number, selected: number) {
  const { width, height } = size
  context.clearRect(0, 0, width, height)
  const tints = colors(graph)
  context.font = '11px "JetBrains Mono", monospace'
  context.textBaseline = 'middle'
  const drawnTo: number[] = []
  for (const span of script.spans) {
    const y = RULER + span.depth * ROW - scroll
    if (span.end < view.from || span.start > view.to || y < RULER - ROW || y > height) continue
    const left = Math.max(0, xOf(span.start, view, width))
    const wide = Math.max(SMALLEST, Math.min(width, xOf(span.end, view, width)) - left - GAP)
    if (left + wide <= (drawnTo[span.depth] ?? -1) + 0.4) continue // hidden behind a neighbour
    drawnTo[span.depth] = left + wide
    const [fill, edge] = tints[graph.partOf[span.node]] ?? ['rgb(255 255 255 / 0.1)', 'rgb(255 255 255 / 0.4)']
    const chosen = span.node === selected
    context.fillStyle = chosen ? edge : fill
    context.fillRect(left, y + GAP, wide, ROW - 2 * GAP)
    if (span.failed) {
      context.fillStyle = '#e5867a'
      context.fillRect(left, y + ROW - 3, wide, 2)
    }
    if (wide > 26) {
      context.save()
      context.beginPath()
      context.rect(left, y, wide - 4, ROW)
      context.clip()
      context.fillStyle = chosen ? '#101112' : '#d6d5d2'
      context.fillText(shortName(graph.functions[span.node].name), left + 5, y + ROW / 2 + 0.5)
      context.restore()
    }
  }
}

/** What moves: the calls that are running now, in the signal colour, and the line of the present moment. */
export function drawNow(context: CanvasRenderingContext2D, size: { width: number; height: number }, running: Span[], view: Window, scroll: number, time: number, hover: number | null) {
  const { width, height } = size
  context.clearRect(0, 0, width, height)
  context.save()
  context.beginPath()
  context.rect(0, RULER, width, height)
  context.clip()
  for (const span of running) {
    const left = Math.max(0, xOf(span.start, view, width))
    const right = Math.min(width, xOf(Math.min(span.end, time), view, width))
    if (right <= 0 || left >= width) continue
    const y = RULER + span.depth * ROW - scroll
    const wide = Math.max(1, right - left - GAP)
    context.fillStyle = 'rgb(243 199 123 / 0.2)'
    context.fillRect(left, y + GAP, wide, ROW - 2 * GAP)
    context.fillStyle = '#f3c77b'
    context.fillRect(left, y + ROW - GAP - 2, wide, 2)
  }
  context.restore()
  if (hover !== null) {
    context.fillStyle = 'rgb(255 255 255 / 0.22)'
    context.fillRect(Math.round(hover), 0, 1, height)
  }
  const x = Math.round(xOf(time, view, width))
  context.fillStyle = '#f3c77b'
  context.fillRect(x, 4, 1.5, height)
  context.beginPath()
  context.roundRect(x - 4, 3, 9, 9, 3)
  context.fill()
}

/** Calls running at `time`, outermost first. Spans are in the order they start. */
export function runningAt(script: RunScript, time: number): Span[] {
  const running: Span[] = []
  for (const span of script.spans) {
    if (span.start > time) break
    if (span.end > time) running[span.depth] = span
  }
  return running.filter(Boolean)
}

export function spanAt(script: RunScript, time: number, depth: number, slack: number): Span | null {
  let best: Span | null = null
  let nearest = slack
  for (const span of script.spans) {
    if (span.start - slack > time) break
    if (span.depth !== depth) continue
    const away = time < span.start ? span.start - time : time > span.end ? time - span.end : 0
    if (away <= nearest) {
      nearest = away
      best = span
    }
  }
  return best
}

/** Where the run goes after a click at `time` on a call: to that moment. A call too short to hit exactly is still met. */
export const momentIn = (span: Span, time: number) => Math.min(Math.max(time, span.start + 1), Math.max(span.start + 1, span.end - 1))
