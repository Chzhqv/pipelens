/** The path of a link: a soft curve. Links between two parts run through the same gates, so they bundle into a tract. */
import type { SceneData } from './types'

export type Curve = [number, number, number, number, number, number, number, number, number, number, number, number]

export function curveBetween(data: SceneData, from: number, to: number): Curve {
  const a = [data.nodes[from * 3], data.nodes[from * 3 + 1], data.nodes[from * 3 + 2]]
  const b = [data.nodes[to * 3], data.nodes[to * 3 + 1], data.nodes[to * 3 + 2]]
  const ballA = data.balls[data.ballOf[from]]
  const ballB = data.balls[data.ballOf[to]]
  const first = [0, 0, 0]
  const second = [0, 0, 0]
  if (ballA && ballB && ballA !== ballB) {
    const centerA = [ballA.x, ballA.y, ballA.z]
    const centerB = [ballB.x, ballB.y, ballB.z]
    const far = Math.hypot(...centerA.map((c, k) => centerB[k] - c)) || 1
    for (let k = 0; k < 3; k++) {
      const way = (centerB[k] - centerA[k]) / far
      first[k] = centerA[k] + way * Math.min(ballA.radius * 1.45, far * 0.45)
      second[k] = centerB[k] - way * Math.min(ballB.radius * 1.45, far * 0.45)
    }
  } else {
    const center = ballA ? [ballA.x, ballA.y, ballA.z] : [0, 0, 0]
    for (let k = 0; k < 3; k++) {
      const middle = (a[k] + b[k]) / 2
      const bend = (center[k] - middle) * 0.34
      first[k] = a[k] + (b[k] - a[k]) * 0.3 + bend
      second[k] = a[k] + (b[k] - a[k]) * 0.7 + bend
    }
  }
  return [...a, ...first, ...second, ...b] as Curve
}

/** The point at `t` (0 to 1) on a curve, written into `out` at `offset`. */
export function pointOn(curve: ArrayLike<number>, at: number, t: number, out: Float32Array, offset: number) {
  const s = 1 - t
  const w0 = s * s * s
  const w1 = 3 * s * s * t
  const w2 = 3 * s * t * t
  const w3 = t * t * t
  for (let k = 0; k < 3; k++) {
    out[offset + k] = w0 * curve[at + k] + w1 * curve[at + 3 + k] + w2 * curve[at + 6 + k] + w3 * curve[at + 9 + k]
  }
}
