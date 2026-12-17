/** From space to the screen: where the balls and the points are, in pixels of the canvas. */
import { type PerspectiveCamera, Vector3 } from 'three'
import type { SceneData, SceneSpot, SceneView } from './types'

const point = new Vector3()

export class ScreenView implements SceneView {
  width = 1
  height = 1
  moving = false
  readonly spots: SceneSpot[]
  private readonly data: SceneData
  private readonly camera: PerspectiveCamera
  private pixels = 1

  constructor(data: SceneData, camera: PerspectiveCamera) {
    this.data = data
    this.camera = camera
    this.spots = data.balls.map(() => ({ x: 0, y: 0, rx: 0, ry: 0 }))
  }

  update(size: { width: number; height: number; scale: number }, moving: boolean): this {
    this.width = size.width
    this.height = size.height
    this.pixels = size.scale
    this.moving = moving
    this.data.balls.forEach((ball, i) => this.put(this.spots[i], ball.x, ball.y, ball.z, ball.radius))
    return this
  }

  spotOf = (node: number): SceneSpot | null => {
    const { nodes, sizes } = this.data
    const spot = { x: 0, y: 0, rx: 0, ry: 0 }
    this.put(spot, nodes[node * 3], nodes[node * 3 + 1], nodes[node * 3 + 2], sizes[node])
    return spot
  }

  /** What is behind the eye is put far outside the picture. */
  private put(spot: SceneSpot, x: number, y: number, z: number, radius: number) {
    point.set(x, y, z).applyMatrix4(this.camera.matrixWorldInverse)
    const depth = -point.z
    point.applyMatrix4(this.camera.projectionMatrix)
    const there = depth > 1
    spot.x = there ? (point.x * 0.5 + 0.5) * this.width : -1e5
    spot.y = there ? (0.5 - point.y * 0.5) * this.height : -1e5
    spot.rx = spot.ry = there ? (radius * this.pixels) / depth : 0
  }
}
