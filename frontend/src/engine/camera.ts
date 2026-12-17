/** The camera: drag, wheel and keys, and calm flights to what is looked at. */
import { PerspectiveCamera, Vector3 } from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'

const FLIGHT_MS = 850
/** A flight that also turns the map takes longer the farther it turns. */
const TURN_MS = 420
const VIEW = new Vector3(0.24, 0.36, 1).normalize()

/** Where we stand, seen from what we look at: angles in radians, and a distance. */
interface Stand {
  yaw: number
  pitch: number
  distance: number
}

interface Flight {
  fromTarget: Vector3
  toTarget: Vector3
  from: Stand
  to: Stand
  start: number
  lasts: number
}

const standOf = (offset: Vector3): Stand => {
  const distance = Math.max(offset.length(), 1e-6)
  return { yaw: Math.atan2(offset.x, offset.z), pitch: Math.asin(Math.min(1, Math.max(-1, offset.y / distance))), distance }
}
const offsetOf = ({ yaw, pitch, distance }: Stand, out = new Vector3()) =>
  out.set(Math.cos(pitch) * Math.sin(yaw), Math.sin(pitch), Math.cos(pitch) * Math.cos(yaw)).multiplyScalar(distance)
const between = (a: number, b: number, t: number) => a + (b - a) * t
const eased = (t: number) => (t < 0.5 ? 8 * t ** 4 : 1 - (-2 * t + 2) ** 4 / 2)

export class CameraRig {
  readonly camera = new PerspectiveCamera(38, 1, 1, 6000)
  readonly controls: OrbitControls
  private flight: Flight | null = null

  constructor(element: HTMLElement, onChange: () => void) {
    this.controls = new OrbitControls(this.camera, element)
    this.controls.enableDamping = true
    this.controls.dampingFactor = 0.11
    this.controls.rotateSpeed = 0.62
    this.controls.zoomSpeed = 0.8
    this.controls.zoomToCursor = true
    this.controls.minDistance = 22
    this.controls.maxDistance = 2600
    this.controls.addEventListener('change', onChange)
    this.controls.addEventListener('start', () => {
      this.flight = null // the person takes over
    })
  }

  resize(width: number, height: number) {
    this.camera.aspect = width / Math.max(1, height)
    this.camera.updateProjectionMatrix()
  }

  /** The distance from which a ball of this radius fills the view. */
  private distanceFor(radius: number): number {
    const half = (this.camera.fov * Math.PI) / 360
    const narrow = Math.atan(Math.tan(half) * Math.min(1, this.camera.aspect))
    return (radius / Math.sin(narrow)) * 1.06
  }

  /** Fly to a ball. Keeps the direction we look from, except for the first view. */
  look(center: Vector3, radius: number, how: { now: number; instant?: boolean; reset?: boolean }) {
    const direction = how.reset ? VIEW.clone() : this.camera.position.clone().sub(this.controls.target).normalize()
    if (direction.lengthSq() < 0.5) direction.copy(VIEW)
    const eye = center.clone().addScaledVector(direction, this.distanceFor(radius))
    if (how.instant) {
      this.flight = null
      this.camera.position.copy(eye)
      this.controls.target.copy(center)
      this.controls.update()
      return
    }
    const from = standOf(this.camera.position.clone().sub(this.controls.target))
    const to = standOf(eye.sub(center))
    // The short way around.
    const turn = Math.atan2(Math.sin(to.yaw - from.yaw), Math.cos(to.yaw - from.yaw))
    to.yaw = from.yaw + turn
    this.flight = { fromTarget: this.controls.target.clone(), toTarget: center.clone(), from, to, start: how.now, lasts: FLIGHT_MS + Math.abs(turn) * TURN_MS }
  }

  /** Turn around the target: keys use this. Angles in radians. */
  turn(sideways: number, up: number) {
    const stand = standOf(this.camera.position.clone().sub(this.controls.target))
    stand.yaw += sideways
    stand.pitch = Math.min(1.45, Math.max(-1.45, stand.pitch + up))
    offsetOf(stand, this.camera.position).add(this.controls.target)
    this.controls.update()
  }

  zoom(factor: number) {
    const offset = this.camera.position.clone().sub(this.controls.target)
    const length = Math.min(this.controls.maxDistance, Math.max(this.controls.minDistance, offset.length() * factor))
    this.camera.position.copy(this.controls.target).addScaledVector(offset.normalize(), length)
    this.controls.update()
  }

  /** One frame. True while the camera still moves. */
  update(now: number): boolean {
    if (this.flight) {
      const { from, to, start, lasts } = this.flight
      const t = Math.min(1, Math.max(0, (now - start) / lasts))
      const way = eased(t)
      this.controls.target.lerpVectors(this.flight.fromTarget, this.flight.toTarget, way)
      const stand = {
        yaw: between(from.yaw, to.yaw, way), pitch: between(from.pitch, to.pitch, way),
        distance: Math.exp(between(Math.log(from.distance), Math.log(to.distance), way)), // zooming feels even this way
      }
      offsetOf(stand, this.camera.position).add(this.controls.target)
      if (t >= 1) this.flight = null
      this.controls.update()
      return true
    }
    return this.controls.update()
  }

  dispose() {
    this.controls.dispose()
  }
}
