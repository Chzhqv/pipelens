/** What is under the mouse. A thousand points are quick to project, so no second render is needed. */
import { type Camera, Vector3 } from 'three'
import type { Pick, SceneData } from './types'

const point = new Vector3()
const REACH = 7 // pixels: small balls are still easy to hit

export function pickAt(data: SceneData, camera: Camera, seen: (node: number) => number, x: number, y: number, size: { width: number; height: number; scale: number }, isOpen: (ball: number) => boolean): Pick {
  let best = -1
  let bestScore = Infinity
  const project = (px: number, py: number, pz: number) => {
    point.set(px, py, pz).applyMatrix4(camera.matrixWorldInverse)
    const depth = -point.z
    point.applyMatrix4(camera.projectionMatrix)
    return { depth, away: Math.hypot((point.x * 0.5 + 0.5) * size.width - x, (0.5 - point.y * 0.5) * size.height - y) }
  }
  for (let i = 0; i < data.sizes.length; i++) {
    if (seen(i) < 0.3) continue
    const { depth, away } = project(data.nodes[i * 3], data.nodes[i * 3 + 1], data.nodes[i * 3 + 2])
    if (depth <= 1) continue
    const radius = Math.max((data.sizes[i] * size.scale) / depth, REACH)
    if (away > radius) continue
    const score = away / radius + depth / 4000 // the nearest to the pointer, then the nearest to the eye
    if (score < bestScore) {
      bestScore = score
      best = i
    }
  }
  if (best >= 0) return { kind: 'node', index: best }
  const nearestOf = (balls: Array<{ x: number; y: number; z: number; radius: number }>, counts: (i: number) => boolean) => {
    let found = -1
    let nearest = Infinity
    balls.forEach((b, i) => {
      if (!counts(i)) return
      const { depth, away } = project(b.x, b.y, b.z)
      if (depth > 1 && away < (b.radius * size.scale) / depth && depth < nearest) {
        nearest = depth
        found = i
      }
    })
    return found
  }
  const group = nearestOf(data.groups, (i) => isOpen(data.groups[i].ball))
  if (group >= 0) return { kind: 'group', index: group }
  const ball = nearestOf(data.balls, () => true)
  return ball >= 0 ? { kind: 'ball', index: ball } : null
}
