/** The camera: drag, wheel and keys, and calm flights to what is looked at. */
import { PerspectiveCamera, Vector3 } from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'

const FLIGHT_MS = 850
const VIEW = new Vector3(0.24, 0.36, 1).normalize()

interface Flight {
  fromTarget: Vector3
  fromEye: Vector3
  toTarget: Vector3
  toEye: Vector3
  start: number
}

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
    this.flight = {
      fromTarget: this.controls.target.clone(), fromEye: this.camera.position.clone(), toTarget: center.clone(), toEye: eye, start: how.now,
    }
  }

  /** Turn around the target: keys use this. Angles in radians. */
  turn(sideways: number, up: number) {
    const offset = this.camera.position.clone().sub(this.controls.target)
    const radius = offset.length()
    const yaw = Math.atan2(offset.x, offset.z) + sideways
    const pitch = Math.min(1.45, Math.max(-1.45, Math.asin(offset.y / radius) + up))
    this.camera.position.set(
      this.controls.target.x + radius * Math.cos(pitch) * Math.sin(yaw),
      this.controls.target.y + radius * Math.sin(pitch),
      this.controls.target.z + radius * Math.cos(pitch) * Math.cos(yaw),
    )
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
      const t = Math.min(1, (now - this.flight.start) / FLIGHT_MS)
      const eased = 1 - (1 - t) ** 4
      this.controls.target.lerpVectors(this.flight.fromTarget, this.flight.toTarget, eased)
      this.camera.position.lerpVectors(this.flight.fromEye, this.flight.toEye, eased)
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
