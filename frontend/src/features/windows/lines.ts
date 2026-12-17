/** The lines of the windows, as SVG paths: from a window to what it belongs to, and from a call to the code it goes to. */
import type { Rect, Spot } from '../../model/stage'

type Point = { x: number; y: number }
const MARGIN = 14 // the free column at the left of the code
const BOW = 34

/** From the nearest point of the window to the rim of the spot. Nothing when they touch. */
export function tether(rect: Rect, spot: Spot): string {
  const x = Math.max(rect.x, Math.min(rect.x + rect.width, spot.x))
  const y = Math.max(rect.y, Math.min(rect.y + rect.height, spot.y))
  const [dx, dy] = [spot.x - x, spot.y - y]
  const length = Math.hypot(dx, dy)
  const rim = length > 0 ? 1 / Math.hypot(dx / length / Math.max(1, spot.rx), dy / length / Math.max(1, spot.ry)) : 0
  const left = length - rim * 0.96
  return left < 4 ? '' : `M${x.toFixed(1)} ${y.toFixed(1)}l${((dx / length) * left).toFixed(1)} ${((dy / length) * left).toFixed(1)}`
}

/** To the next piece of code in the same window: under the line, and down the margin. */
export function leadDown(from: Point, to: Point): string {
  const x = to.x - MARGIN
  const turn = Math.max(0, Math.min(6, (to.y - from.y) / 2 - 2))
  return `M${from.x} ${from.y}H${x + turn}q${-turn} 0 ${-turn} ${turn}V${to.y - turn}q0 ${turn} ${turn} ${turn}H${to.x - 4}`
}

type Curve = [x1: number, y1: number, cx1: number, cx2: number, x2: number, y2: number]
const SAMPLES = 24

/** How much of the way lies over windows or outside the stage. */
function hidden([x1, y1, cx1, cx2, x2, y2]: Curve, windows: Rect[], width: number): number {
  let count = 0
  for (let i = 1; i < SAMPLES; i++) {
    const t = i / SAMPLES
    const s = 1 - t
    const x = s ** 3 * x1 + 3 * s * s * t * cx1 + 3 * s * t * t * cx2 + t ** 3 * x2
    const y = s * s * (1 + 2 * t) * y1 + t * t * (1 + 2 * s) * y2
    if (x < 3 || x > width - 3) count += 1
    count += windows.filter((w) => x > w.x + 1 && x < w.x + w.width - 1 && y > w.y + 1 && y < w.y + w.height - 1).length
  }
  return count
}

/** To another window: the underline goes on to the edge, and a bow leads over. Of all ways it takes the one that hides the least code, and then the shortest. */
export function leadOver(from: Point, to: Point, own: Rect, other: Rect, windows: Rect[], width: number): string {
  let best: Curve | null = null
  let least = Infinity
  for (const leaves of [1, -1]) {
    for (const arrives of [-1, 1]) {
      const [x1, x2] = [leaves > 0 ? own.x + own.width : own.x, arrives > 0 ? other.x + other.width : other.x]
      const away = Math.abs(x1 - x2) / 2
      for (const bow of leaves === arrives ? [BOW + away, BOW * 0.7] : [Math.max(12, away), BOW, BOW * 3]) {
        const curve: Curve = [x1, from.y, x1 + leaves * bow, x2 + arrives * bow, x2, to.y]
        const cost = hidden(curve, windows, width) * 200 + Math.abs(x1 - from.x) + Math.hypot(x2 - x1, to.y - from.y) + bow + (arrives > 0 ? other.width * 0.3 : 0)
        if (cost >= least) continue
        least = cost
        best = curve
      }
    }
  }
  const [x1, y1, cx1, cx2, x2, y2] = best!
  return `M${from.x} ${from.y}H${x1}C${cx1} ${y1} ${cx2} ${y2} ${x2} ${y2}`
}
