/**
 * Where everything sits in space. Parts are balls that pull on each other by how much they call each other; inside a
 * part, functions of one file stay together. No random numbers: the same project always gives the same picture.
 * Pure numbers in, pure numbers out, so it runs in a worker (layout.worker.ts) and in a test.
 */

export interface LayoutInput {
  parts: number
  partOf: Int16Array
  fileOf: Int32Array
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
}

const GOLDEN = Math.PI * (3 - Math.sqrt(5))
/** Pull to the middle, per axis: the whole becomes a flat, wide cloud that fits a screen and hides little behind itself. */
const SETTLE = [0.006, 0.013, 0.042]
const ROUNDS = 130

export const partRadius = (functions: number) => 7 + 8.6 * Math.cbrt(functions)
export const nodeSize = (degree: number) => Math.min(3.9, 1.05 + 0.46 * Math.sqrt(degree))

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
    out.set([x * far, y * far * 0.6, z * far * 0.35, radius[part]], part * 4)
  })
  const rounds = 520
  for (let round = 0; round < rounds; round++) {
    const cool = 1 - round / rounds
    for (let a = 0; a < n; a++) {
      for (let b = a + 1; b < n; b++) {
        const way = [0, 1, 2].map((k) => out[b * 4 + k] - out[a * 4 + k])
        const distance = Math.hypot(...way) || 1
        const pull = Math.log1p(weight[a * n + b])
        const wanted = (radius[a] + radius[b]) * (pull > 0 ? 1.12 + 0.4 / pull : 1.5)
        // Too close always pushes apart; too far pulls only when they call each other.
        const gap = distance - wanted
        const force = gap < 0 ? gap * 0.3 : gap * Math.min(0.1, 0.018 * pull) * cool
        const share = radius[b] ** 2 / (radius[a] ** 2 + radius[b] ** 2)
        for (let k = 0; k < 3; k++) {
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

/** Places the functions of one part around the origin, inside `radius`. */
function placeInside(members: number[], input: LayoutInput, links: Array<[number, number]>, outward: Float32Array, radius: number): Float32Array {
  const n = members.length
  const at = new Float32Array(n * 3)
  if (n === 1) return at
  const files = [...new Set(members.map((f) => input.fileOf[f]))]
  const seat = new Map(files.map((file, i) => [file, onSphere(i, files.length)]))
  const inFile = new Map<number, number>()
  for (const f of members) inFile.set(input.fileOf[f], (inFile.get(input.fileOf[f]) ?? 0) + 1)
  const filled = new Map<number, number>()
  members.forEach((f, i) => {
    const [x, y, z] = files.length === 1 ? [0, 0, 0] : seat.get(input.fileOf[f])!
    const k = filled.get(input.fileOf[f]) ?? 0
    filled.set(input.fileOf[f], k + 1)
    const [ox, oy, oz] = onSphere(k, inFile.get(input.fileOf[f])!)
    const ring = radius * 0.11 * Math.cbrt(k + 1)
    at.set([x * radius * 0.58 + ox * ring, y * radius * 0.58 + oy * ring, z * radius * 0.58 + oz * ring], i * 3)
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
  const seat = new Int32Array(count)
  input.partOf.forEach((part, f) => {
    if (part >= 0) seat[f] = members[part].push(f) - 1
  })
  const parts = placeParts(input, members.map((m) => m.length))
  const inner: Array<Array<[number, number]>> = members.map(() => [])
  const outward = members.map((m) => new Float32Array(m.length * 3))
  for (let i = 0; i < input.from.length; i++) {
    const [f, t] = [input.from[i], input.to[i]]
    const [a, b] = [input.partOf[f], input.partOf[t]]
    if (a < 0 || b < 0 || f === t) continue
    if (a === b) {
      inner[a].push([seat[f], seat[t]])
      continue
    }
    // A function that talks to another part sits on that side of its own part.
    const d = [0, 1, 2].map((k) => parts[b * 4 + k] - parts[a * 4 + k])
    const far = Math.hypot(...d) || 1
    for (let k = 0; k < 3; k++) {
      outward[a][seat[f] * 3 + k] += d[k] / far
      outward[b][seat[t] * 3 + k] -= d[k] / far
    }
  }
  const nodes = new Float32Array(count * 3)
  members.forEach((list, part) => {
    if (!list.length) return
    const local = placeInside(list, input, inner[part], outward[part], parts[part * 4 + 3])
    list.forEach((f, i) => {
      for (let k = 0; k < 3; k++) nodes[f * 3 + k] = parts[part * 4 + k] + local[i * 3 + k]
    })
  })
  return { nodes, sizes: Float32Array.from(input.degree, nodeSize), parts }
}
