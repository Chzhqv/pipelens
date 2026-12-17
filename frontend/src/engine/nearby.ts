/**
 * Which balls are open. A ball opens as one goes into it: the groups inside get their shells and names. It depends
 * only on how large the ball is on the screen, so the wheel, a click and a flight all do the same.
 */
import { Shells, type Uniforms } from './layers'
import type { SceneData, SceneView } from './types'

/** The radius of a ball as a share of the stage, where it begins to open and where it is open. */
const BEGINS = 0.2
const OPEN = 0.32
const STRENGTH = 0.8

export class Nearby {
  readonly shells: Shells
  /** For each ball, 0 closed to 1 open. */
  readonly open: Float32Array
  private readonly data: SceneData

  constructor(data: SceneData, uniforms: Uniforms) {
    this.data = data
    this.open = new Float32Array(data.balls.length)
    this.shells = new Shells(data.groups.map((group) => ({ ...group, tint: data.balls[group.ball].tint })), uniforms, 7)
    this.shells.mesh.visible = false
  }

  update(view: SceneView, seen: (ball: number) => number) {
    const size = Math.min(view.width, view.height)
    let changed = false
    view.spots.forEach(({ x, y, rx }, ball) => {
      const inView = x > -rx && y > -rx && x < view.width + rx && y < view.height + rx
      const open = inView && seen(ball) > 0.3 ? Math.min(1, Math.max(0, (rx / size - BEGINS) / (OPEN - BEGINS))) : 0
      changed ||= Math.abs(open - this.open[ball]) > 0.004
      this.open[ball] = open
    })
    if (!changed) return
    this.data.groups.forEach((group, i) => this.shells.set(i, this.open[group.ball] * STRENGTH, 0))
    this.shells.mesh.visible = this.open.some((open) => open > 0) // mostly no ball is open: then nothing is drawn
  }
}
