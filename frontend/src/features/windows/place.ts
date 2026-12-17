/**
 * Finds a place for each window: close to what it belongs to, clear of the other windows, and covering as little of
 * the boxes as can be. Every place has a cost, and the cheapest wins. Same input, same places.
 */
import type { Rect, Spot } from '../../model/stage'

export interface Wanted {
  /** What the window belongs to. */
  spot: Spot
  width: number
  height: number
  /** Where it was, as an offset from the spot: staying is worth something, so windows do not jump about. */
  was: { x: number; y: number } | null
}

export interface Room {
  width: number
  height: number
  /** Better not covered. `weight`: how much it matters, 1 for a ball with code. */
  boxes: Array<{ spot: Spot; weight: number }>
  /** Never covered: buttons, and the function that is looked at. */
  taken: Rect[]
}

export interface Place {
  x: number
  y: number
  /** It lies over another window, or over something that must stay free: there was no room. */
  crowded: boolean
  /** It lies over much of a ball that matters. */
  hides: boolean
}

const EDGE = 8
const GAP = 9
const ANGLES = 24
/** How far from the spot, in half sizes of it: partly over its rim, beside it, and farther out. */
const REACH = [0.8, 1.08, 1.5, 2.1, 3]
const PASSES = 3
/** What each pixel over another window or a button costs. Far more than any other reason. */
const OVERLAP = 60
/** More than this share of a ball under a window is too much. */
const HIDES = 0.25
const STACK_GAP = 14

export function shared(a: Rect, b: Rect, gap = 0): number {
  const width = Math.min(a.x + a.width, b.x + b.width) - Math.max(a.x, b.x) + gap
  const height = Math.min(a.y + a.height, b.y + b.height) - Math.max(a.y, b.y) + gap
  return width > 0 && height > 0 ? width * height : 0
}

/** The inner part of a round thing: its corners are empty. */
const core = ({ x, y, rx, ry }: Spot): Rect => ({ x: x - rx * 0.78, y: y - ry * 0.78, width: rx * 1.56, height: ry * 1.56 })
const clamp = (value: number, low: number, high: number) => Math.max(low, Math.min(high, value))

/** The distance from the middle of a box to its border, going that way. */
const toBorder = (halfWidth: number, halfHeight: number, dx: number, dy: number) =>
  Math.min(halfWidth / Math.max(1e-6, Math.abs(dx)), halfHeight / Math.max(1e-6, Math.abs(dy)))

function placesFor({ spot, width, height, was }: Wanted, room: Room): Rect[] {
  const places: Rect[] = []
  const add = (x: number, y: number) =>
    places.push({ x: clamp(x, EDGE, room.width - width - EDGE), y: clamp(y, EDGE, room.height - height - EDGE), width, height })
  if (was) add(spot.x + was.x, spot.y + was.y)
  for (let a = 0; a < ANGLES; a++) {
    const [dx, dy] = [Math.cos((a / ANGLES) * 2 * Math.PI), Math.sin((a / ANGLES) * 2 * Math.PI)]
    const rim = 1 / Math.hypot(dx / Math.max(1, spot.rx), dy / Math.max(1, spot.ry))
    for (const reach of REACH) {
      const away = rim * reach + toBorder(width / 2, height / 2, dx, dy)
      add(spot.x + dx * away - width / 2, spot.y + dy * away - height / 2)
    }
  }
  return places
}

export function placeWindows(wanted: Wanted[], room: Room): Place[] {
  const inner = room.boxes.map((box) => ({ rect: core(box.spot), weight: box.weight }))
  const options = wanted.map((one) => placesFor(one, room))
  const chosen: Array<Rect | null> = wanted.map(() => null)
  const overTaken = (rect: Rect) => room.taken.reduce((area, other) => area + shared(rect, other, GAP), 0)
  const overWindows = (rect: Rect, self: number) => {
    let area = 0
    for (let i = 0; i < chosen.length; i++) if (i !== self && chosen[i]) area += shared(rect, chosen[i]!, GAP)
    return area
  }
  /** What a place costs wherever the other windows are: worked out once, the passes only add the windows. */
  const ownCost = (rect: Rect, self: number) => {
    const { spot, was } = wanted[self]
    let sum = overTaken(rect) * OVERLAP
    for (const { rect: box, weight } of inner) sum += shared(rect, box) * weight
    const [dx, dy] = [rect.x + rect.width / 2 - spot.x, rect.y + rect.height / 2 - spot.y]
    const length = Math.max(1, Math.hypot(dx, dy))
    const rim = 1 / Math.hypot(dx / length / Math.max(1, spot.rx), dy / length / Math.max(1, spot.ry))
    sum += Math.max(0, length - rim - toBorder(rect.width / 2, rect.height / 2, dx / length, dy / length)) * 70
    // Outwards, away from the middle: there is more room, and the lines do not cross.
    const [ox, oy] = [spot.x - room.width / 2, spot.y - room.height / 2]
    sum += (1 - (dx * ox + dy * oy) / (length * Math.max(1, Math.hypot(ox, oy)))) * 1400
    if (was) sum += Math.min(9000, Math.hypot(rect.x - spot.x - was.x, rect.y - spot.y - was.y) * 45)
    return sum
  }
  const own = options.map((places, i) => places.map((rect) => ownCost(rect, i)))
  for (let pass = 0; pass < PASSES; pass++) {
    wanted.forEach((_, i) => {
      let best = Infinity
      options[i].forEach((rect, o) => {
        if (own[i][o] >= best) return
        const sum = own[i][o] + overWindows(rect, i) * OVERLAP
        if (sum >= best) return
        best = sum
        chosen[i] = rect
      })
    })
  }
  const hides = (rect: Rect) => inner.some(({ rect: box, weight }) => weight === 1 && shared(rect, box) > box.width * box.height * HIDES)
  return chosen.map((rect, i) => ({ x: rect!.x, y: rect!.y, crowded: overTaken(rect!) + overWindows(rect!, i) > 0, hides: hides(rect!) }))
}

/** In a place of their own: one below the other, in the order of the calls. */
export function stackWindows(wanted: Array<{ width: number; height: number }>, room: Rect): Place[] {
  let y = room.y
  return wanted.map(({ height }) => {
    const place = { x: room.x, y, crowded: y + height > room.y + room.height, hides: false }
    y += height + STACK_GAP
    return place
  })
}
