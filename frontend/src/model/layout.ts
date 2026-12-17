/**
 * Where everything sits in space. Parts are balls that pull on each other by how much they call each other; inside a
 * part, each group of functions has a smaller ball of its own on one side. No random numbers: the same project always gives the same picture.
 * Pure numbers in, pure numbers out, so it runs in a worker (layout.worker.ts) and in a test.
 */

export interface LayoutInput {
  parts: number
  partOf: Int16Array
  groups: number
  /** Group of each function, -1 when its part is not divided. */
  groupOf: Int32Array
  from: Int32Array
  to: Int32Array
  degree: Uint16Array
}

export interface Layout {
  /** x, y, z per function. */
  nodes: Float32Array
  /** Radius of each function's ball. */
  sizes: Float32Array
  /** x, y, z, radius per part. */
  parts: Float32Array
  /** x, y, z, radius per group. */
  groups: Float32Array
}

const GOLDEN = Math.PI * (3 - Math.sqrt(5))
/** Pull to the middle, per axis: the whole becomes a flat, wide cloud that fits a screen. */
const SETTLE = [0.005, 0.009, 0.11]
/** Free space between two parts, seen from the front, as a share of their radii: none hides another. */
const APART = 1.42
const ROUNDS = 130

export const partRadius = (functions: number) => 8 + 10.6 * Math.cbrt(functions)
/** How large a function is drawn: by its share of the connections of the busiest one, on one scale for the whole project. */
export const nodeSize = (degree: number, most: number) => 1 + 3.9 * Math.sqrt(degree / Math.max(MOST_AT_LEAST, most))
/** In a small project nothing is busy: there the largest is not drawn as if it were. */
const MOST_AT_LEAST = 16

/** Point number i of n, evenly spread over a ball's surface. */
function onSphere(i: number, n: number): [number, number, number] {
  const y = n === 1 ? 0 : 1 - (2 * (i + 0.5)) / n
  const r = Math.sqrt(1 - y * y)
  return [Math.cos(GOLDEN * i) * r, y, Math.sin(GOLDEN * i) * r]
}

function placeParts(input: LayoutInput, sizes: number[]): Float32Array {
  const n = input.parts
  const out = new Float32Array(n * 4)
  const weight = new Float32Array(n * n)
  for (let i = 0; i < input.from.length; i++) {
    const a = input.partOf[input.from[i]]
    const b = input.partOf[input.to[i]]
    if (a >= 0 && b >= 0 && a !== b) {
      weight[a * n + b] += 1
      weight[b * n + a] += 1
    }
  }
  const radius = sizes.map((count) => partRadius(count))
  const order = sizes.map((_, i) => i).sort((a, b) => sizes[b] - sizes[a] || a - b)
  const spread = radius.reduce((sum, r) => sum + r, 0) / 2.4
  order.forEach((part, rank) => {
    const [x, y, z] = onSphere(rank, n)
    const far = rank === 0 ? 0 : spread
    out.set([x * far, y * far * 0.8, z * far * 0.35, radius[part]], part * 4)
  })
  const rounds = 520
  for (let round = 0; round < rounds; round++) {
    const cool = 1 - round / rounds
    for (let a = 0; a < n; a++) {
      for (let b = a + 1; b < n; b++) {
        // Too close always pushes apart, and depth does not count: one behind the other is too close as well. Too far
        // pulls only when they call each other.
        const way = [0, 1].map((k) => out[b * 4 + k] - out[a * 4 + k])
        const distance = Math.hypot(...way) || 1
        const pull = Math.log1p(weight[a * n + b])
        const gap = distance - (radius[a] + radius[b]) * (APART + (pull > 0 ? 0.25 / pull : 0.3))
        const force = gap < 0 ? gap * 0.3 : gap * Math.min(0.1, 0.018 * pull) * cool
        const share = radius[b] ** 2 / (radius[a] ** 2 + radius[b] ** 2)
        for (let k = 0; k < 2; k++) {
          const step = (way[k] / distance) * force
          out[a * 4 + k] += step * share
          out[b * 4 + k] -= step * (1 - share)
        }
      }
    }
    for (let a = 0; a < n; a++) for (let k = 0; k < 3; k++) out[a * 4 + k] *= 1 - SETTLE[k] * cool
  }
  return out
}

/** Finds points that are close to each other without comparing all with all: large parts stay quick. */
class Cells {
  private readonly side: number
  private readonly half: number
  private readonly size: number
  private readonly head: Int32Array
  private readonly next: Int32Array
  private readonly cellOf: Int32Array

  constructor(radius: number, size: number, points: number) {
    this.size = size
    this.half = radius + size
    this.side = Math.ceil((this.half * 2) / size) + 1
    this.head = new Int32Array(this.side ** 3)
    this.next = new Int32Array(points)
    this.cellOf = new Int32Array(points)
  }

  fill(at: Float32Array) {
    this.head.fill(-1)
    const along = (v: number) => Math.min(this.side - 1, Math.max(0, Math.floor((v + this.half) / this.size)))
    for (let i = this.next.length - 1; i >= 0; i--) {
      const cell = (along(at[i * 3]) * this.side + along(at[i * 3 + 1])) * this.side + along(at[i * 3 + 2])
      this.cellOf[i] = cell
      this.next[i] = this.head[cell]
      this.head[cell] = i
    }
  }

  /** Every pair in the same or in touching cells, once. */
  eachNear(visit: (a: number, b: number) => void) {
    const { side, head, next } = this
    for (let a = 0; a < next.length; a++) {
      const cell = this.cellOf[a]
      const [x, y, z] = [Math.floor(cell / side / side), Math.floor(cell / side) % side, cell % side]
      for (let i = Math.max(0, x - 1); i <= Math.min(side - 1, x + 1); i++) {
        for (let j = Math.max(0, y - 1); j <= Math.min(side - 1, y + 1); j++) {
          for (let k = Math.max(0, z - 1); k <= Math.min(side - 1, z + 1); k++) {
            for (let b = head[(i * side + j) * side + k]; b >= 0; b = next[b]) if (b > a) visit(a, b)
          }
        }
      }
    }
  }
}

/** How much of the disc that one sees of a ball goes to its groups, and the largest a single one may be. */
const FILLED = 0.5
const LARGEST = 0.62
/** Groups stand next to each other and not behind each other, seen from the front. */
const DEPTH = 0.16

/** Gives each group of a part its own side: x, y, z from the middle of the part, and a radius. They never overlap, and their sizes follow the number of functions, so all are equally dense. */
function placeGroups(counts: number[], outward: number[][], radius: number): number[][] {
  const all = counts.reduce((sum, c) => sum + c, 0)
  const order = counts.map((_, i) => i).sort((a, b) => counts[b] - counts[a] || a - b)
  const size = Math.min(LARGEST, Math.sqrt(FILLED / counts.reduce((sum, c) => sum + Math.cbrt(c / all) ** 2, 0)))
  const at: number[][] = counts.map((count) => [0, 0, 0, radius * size * Math.cbrt(count / all)])
  order.forEach((group, rank) => {
    const angle = GOLDEN * rank
    // The side it has most to do with, and a place of its own so that two with the same side come apart.
    const [ox, oy, oz] = outward[group]
    const pull = Math.hypot(ox, oy, oz) || 1
    const way = [ox / pull + Math.cos(angle) * 0.8, oy / pull + Math.sin(angle) * 0.8, (oz / pull) * DEPTH]
    for (let k = 0; k < 3; k++) at[group][k] = way[k] * radius * 0.4
  })
  let tightest = 1
  for (let round = 0; round < 400; round++) {
    tightest = 1
    for (let a = 0; a < at.length; a++) {
      for (let b = a + 1; b < at.length; b++) {
        const way = [0, 1, 2].map((k) => at[b][k] - at[a][k])
        const distance = Math.hypot(...way) || 0.01
        const wanted = (at[a][3] + at[b][3]) * 1.08
        if (distance >= wanted) continue
        tightest = Math.min(tightest, distance / wanted)
        for (let k = 0; k < 3; k++) {
          const step = (way[k] / distance) * (wanted - distance) * 0.5
          at[a][k] -= step
          at[b][k] += step
        }
      }
    }
    for (const group of at) {
      group[2] = Math.max(-radius * DEPTH, Math.min(radius * DEPTH, group[2]))
      const far = Math.hypot(group[0], group[1], group[2])
      const limit = radius * 0.93 - group[3]
      if (far > limit) for (let k = 0; k < 3; k++) group[k] *= limit / far
    }
  }
  return at.map(([x, y, z, r]) => [x, y, z, r * tightest])
}

/** Places functions around the origin, inside `radius`: the one with the most connections in the middle. */
function placeInside(members: number[], input: LayoutInput, links: Array<[number, number]>, outward: Float32Array, radius: number): Float32Array {
  const n = members.length
  const at = new Float32Array(n * 3)
  if (n === 1) return at
  const order = members.map((_, i) => i).sort((a, b) => input.degree[members[b]] - input.degree[members[a]] || a - b)
  order.forEach((i, rank) => {
    const ring = radius * 0.8 * Math.cbrt(rank / n)
    onSphere(rank, n).forEach((way, k) => {
      at[i * 3 + k] = way * ring
    })
  })
  const space = (radius / Math.cbrt(n)) * 1.5
  const cells = new Cells(radius, space, n)
  const move = new Float32Array(n * 3)
  for (let round = 0; round < ROUNDS; round++) {
    const cool = 0.12 + 0.88 * (1 - round / ROUNDS)
    move.fill(0)
    cells.fill(at)
    cells.eachNear((a, b) => {
      const dx = at[b * 3] - at[a * 3]
      const dy = at[b * 3 + 1] - at[a * 3 + 1]
      const dz = at[b * 3 + 2] - at[a * 3 + 2]
      const d2 = dx * dx + dy * dy + dz * dz + 0.01
      if (d2 > space * space) return
      const d = Math.sqrt(d2)
      const push = ((space - d) / d) * 0.24
      move[a * 3] -= dx * push
      move[a * 3 + 1] -= dy * push
      move[a * 3 + 2] -= dz * push
      move[b * 3] += dx * push
      move[b * 3 + 1] += dy * push
      move[b * 3 + 2] += dz * push
    })
    for (const [a, b] of links) {
      for (let k = 0; k < 3; k++) {
        const d = (at[b * 3 + k] - at[a * 3 + k]) * 0.02
        move[a * 3 + k] += d
        move[b * 3 + k] -= d
      }
    }
    for (let i = 0; i < n; i++) {
      let far = 0
      for (let k = 0; k < 3; k++) {
        at[i * 3 + k] += (move[i * 3 + k] + outward[i * 3 + k] * radius * 0.006) * cool
        far += at[i * 3 + k] ** 2
      }
      far = Math.sqrt(far)
      const limit = radius * 0.86
      if (far > limit) for (let k = 0; k < 3; k++) at[i * 3 + k] *= limit / far
    }
  }
  return at
}

export function computeLayout(input: LayoutInput): Layout {
  const count = input.partOf.length
  const members: number[][] = Array.from({ length: input.parts }, () => [])
  input.partOf.forEach((part, f) => {
    if (part >= 0) members[part].push(f)
  })
  const parts = placeParts(input, members.map((m) => m.length))
  // What is placed together: the groups, and after them each part that has none.
  const homes: number[][] = Array.from({ length: input.groups + input.parts }, () => [])
  const homeOf = (f: number) => (input.groupOf[f] >= 0 ? input.groupOf[f] : input.groups + input.partOf[f])
  const seat = new Int32Array(count)
  input.partOf.forEach((part, f) => {
    if (part >= 0) seat[f] = homes[homeOf(f)].push(f) - 1
  })
  const inner: Array<Array<[number, number]>> = homes.map(() => [])
  const outward = homes.map((m) => new Float32Array(m.length * 3))
  const sides = homes.map(() => [0, 0, 0])
  for (let i = 0; i < input.from.length; i++) {
    const [f, t] = [input.from[i], input.to[i]]
    const [a, b] = [input.partOf[f], input.partOf[t]]
    if (a < 0 || b < 0 || f === t) continue
    const [from, to] = [homeOf(f), homeOf(t)]
    if (from === to) inner[from].push([seat[f], seat[t]])
    if (a === b) continue
    // What talks to another part sits on that side of its own part.
    const d = [0, 1, 2].map((k) => parts[b * 4 + k] - parts[a * 4 + k])
    const far = Math.hypot(...d) || 1
    for (let k = 0; k < 3; k++) {
      outward[from][seat[f] * 3 + k] += d[k] / far
      outward[to][seat[t] * 3 + k] -= d[k] / far
      sides[from][k] += d[k] / far
      sides[to][k] -= d[k] / far
    }
  }
  const nodes = new Float32Array(count * 3)
  const groups = new Float32Array(input.groups * 4)
  const fill = (home: number, x: number, y: number, z: number, radius: number) => {
    const local = placeInside(homes[home], input, inner[home], outward[home], radius)
    homes[home].forEach((f, i) => nodes.set([x + local[i * 3], y + local[i * 3 + 1], z + local[i * 3 + 2]], f * 3))
  }
  members.forEach((list, part) => {
    if (!list.length) return
    const [x, y, z, radius] = parts.subarray(part * 4, part * 4 + 4)
    const mine = [...new Set(list.map((f) => input.groupOf[f]))].filter((g) => g >= 0)
    if (mine.length === 0) return fill(input.groups + part, x, y, z, radius)
    placeGroups(mine.map((g) => homes[g].length), mine.map((g) => sides[g]), radius).forEach(([gx, gy, gz, r], i) => {
      groups.set([x + gx, y + gy, z + gz, r], mine[i] * 4)
      fill(mine[i], x + gx, y + gy, z + gz, r)
    })
  })
  const most = input.degree.reduce((max, d) => Math.max(max, d), 0)
  return { nodes, sizes: Float32Array.from(input.degree, (d) => nodeSize(d, most)), parts, groups }
}
