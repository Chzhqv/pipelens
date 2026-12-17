/** The lines of the windows, as SVG paths: from a window to what it belongs to, and from a call to the code it goes to. */
import type { Rect, Spot } from '../../model/stage'

type Point = { x: number; y: number }
const MARGIN = 14 // the free column at the left of the code
const BOW = 34
const OVERLAP = 90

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

/** To another window: the underline goes on to the edge, and a bow leads over. It leaves and arrives where the way is free. */
export function leadOver(from: Point, to: Point, own: Rect, other: Rect, width: number): string {
  const [ownRight, otherRight] = [own.x + own.width, other.x + other.width]
  // Windows at different heights may overlap a little and still count as side by side.
  const spare = other.y >= own.y + own.height || own.y >= other.y + other.height ? OVERLAP : 0
  let [leaves, arrives] = [1, -1]
  if (otherRight <= own.x + spare) [leaves, arrives] = [-1, 1]
  // One above the other: around the side where there is room.
  else if (other.x < ownRight - spare) leaves = arrives = Math.max(ownRight, otherRight) + BOW < width ? 1 : -1
  const [x1, x2] = [leaves > 0 ? ownRight : own.x, arrives > 0 ? otherRight : other.x]
  const bow = leaves === arrives ? BOW + Math.abs(x1 - x2) / 2 : Math.max(12, Math.abs(x2 - x1) / 2)
  return `M${from.x} ${from.y}H${x1}C${x1 + leaves * bow} ${from.y} ${x2 + arrives * bow} ${to.y} ${x2} ${to.y}`
}
