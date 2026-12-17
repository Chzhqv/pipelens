/**
 * The 3D map. Give it positions, tell it what to focus on and which signals to show; it draws, and reports what the
 * person points at. It draws only when something changed: a still map costs nothing.
 */
import { Color, Scene, SRGBColorSpace, Vector2, Vector3, WebGLRenderer } from 'three'
import { SIGNAL } from '../shared/palette'
import { CameraRig } from './camera'
import { Labels } from './labels'
import { makeLinks, makeNodes, Pulses, Shells } from './layers'
import { Nearby } from './nearby'
import { pickAt } from './picking'
import { StateTexture } from './stateTexture'
import type { Pick, SceneData, SceneEvents, SceneFocus, SceneSignals } from './types'
import { ScreenView } from './view'

const GROUND: [number, number, number] = [0.071, 0.075, 0.078] // --stage
const same = (a: Pick, b: Pick) => a?.kind === b?.kind && a?.index === b?.index

export class MapScene {
  private readonly renderer: WebGLRenderer
  private readonly scene = new Scene()
  private readonly rig: CameraRig
  private readonly labels: Labels
  private readonly view: ScreenView
  private readonly nodes: StateTexture
  private readonly links: StateTexture
  private readonly shells: Shells
  private readonly nearby: Nearby
  private readonly pulses: Pulses
  private readonly uniforms
  private readonly data: SceneData
  private readonly events: SceneEvents
  private readonly container: HTMLElement
  private readonly observer: ResizeObserver
  private size = { width: 1, height: 1, scale: 1 }
  private focus: SceneFocus | null = null
  private hover: Pick = null
  private lit = false
  private frame = 0
  private pointer: { x: number; y: number } | null = null
  private pressed = { x: 0, y: 0 }
  private placed = false
  reducedMotion = false

  constructor(container: HTMLElement, data: SceneData, events: SceneEvents) {
    this.container = container
    this.data = data
    this.events = events
    this.renderer = new WebGLRenderer({ antialias: true, alpha: false, powerPreference: 'high-performance' })
    this.renderer.setClearColor(new Color().setRGB(...GROUND, SRGBColorSpace))
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    this.renderer.sortObjects = true
    const canvas = this.renderer.domElement
    canvas.setAttribute('role', 'img')
    canvas.setAttribute('aria-label', '3D map of the project. Drag to turn, scroll to zoom. The explorer lists the same content.')
    container.append(canvas)
    this.nodes = new StateTexture(Math.max(1, data.sizes.length))
    this.links = new StateTexture(Math.max(1, data.from.length))
    const common = {
      uSignal: { value: new Vector3(...SIGNAL) }, uGround: { value: new Vector3(...GROUND) },
      uScale: { value: 1 }, uDepth: { value: new Vector2(1, 2) },
    }
    this.uniforms = common
    this.shells = new Shells(data.balls, common)
    this.nearby = new Nearby(data, common)
    this.pulses = new Pulses(data, common)
    this.scene.add(
      this.shells.mesh, this.nearby.shells.mesh, makeLinks(data, { ...common, uState: { value: this.links.texture } }),
      ...makeNodes(data, { ...common, uState: { value: this.nodes.texture } }), this.pulses.points,
    )
    this.rig = new CameraRig(canvas, () => this.wake())
    this.labels = new Labels(container, data)
    this.view = new ScreenView(data, this.rig.camera)
    canvas.addEventListener('pointermove', this.onMove)
    canvas.addEventListener('pointerleave', this.onLeave)
    canvas.addEventListener('pointerdown', this.onDown)
    canvas.addEventListener('click', this.onClick)
    canvas.addEventListener('dblclick', this.onDouble)
    this.observer = new ResizeObserver(() => this.resize())
    this.observer.observe(container)
    this.resize()
  }

  /** Ask for a frame. Several calls before it give one frame. */
  wake = () => {
    if (this.frame === 0) this.frame = requestAnimationFrame(this.draw)
  }

  setFocus(focus: SceneFocus) {
    this.focus = focus
    focus.nodes.forEach((seen, i) => this.nodes.set(i, 1, seen))
    focus.links.forEach((seen, i) => this.links.set(i, 0, seen))
    this.mark()
    this.labels.focus(focus)
    this.links.upload()
    this.warmShells(null)
    this.wake()
  }

  /** Something lies over the map: names keep clear of it, and the balls named there get no second name. */
  cover(rects: Array<{ x: number; y: number; width: number; height: number }>, named: number[]) {
    this.labels.cover(rects, named)
    this.wake()
  }

  /** Whether the node is on the canvas, not at its very edge. */
  sees(node: number): boolean {
    const spot = this.view.spotOf(node)!
    return spot.x > 30 && spot.y > 30 && spot.x < this.size.width - 30 && spot.y < this.size.height - 30
  }

  /** Move the view to these nodes, or to everything. With `around`, that node is in the middle. */
  lookAt(nodes: number[] | null, { reset = false, around = -1 } = {}) {
    const center = new Vector3()
    let radius = 0
    const point = new Vector3()
    if (nodes && nodes.length > 0) {
      for (const i of nodes) center.add(point.fromArray(this.data.nodes, i * 3))
      center.divideScalar(nodes.length)
      if (around >= 0) center.fromArray(this.data.nodes, around * 3)
      for (const i of nodes) radius = Math.max(radius, point.fromArray(this.data.nodes, i * 3).distanceTo(center) + this.data.sizes[i])
      // Never so close that the surroundings are lost.
      const ball = this.data.balls[this.data.ballOf[nodes[0]]]
      radius = Math.max(radius * 1.12, (ball?.radius ?? 40) * 0.72)
    } else {
      const { balls } = this.data
      const low = new Vector3(Infinity, Infinity, Infinity)
      const high = low.clone().negate()
      for (const b of balls) {
        low.min(point.set(b.x - b.radius, b.y - b.radius, b.z - b.radius))
        high.max(point.set(b.x + b.radius, b.y + b.radius, b.z + b.radius))
      }
      if (balls.length) center.addVectors(low, high).divideScalar(2)
      // The frame is wide: the height decides, and the width only where it is the larger need.
      radius = Math.max((high.y - low.y) / 2, (high.x - low.x) / 2 / Math.max(1, this.rig.camera.aspect)) * 1.06 || 60
    }
    const instant = !this.placed || this.reducedMotion
    this.rig.look(center, radius, { now: performance.now(), instant, reset: reset || !this.placed })
    this.placed = true
    this.wake()
  }

  turn(sideways: number, up: number) {
    this.rig.turn(sideways, up)
    this.wake()
  }

  zoom(factor: number) {
    this.rig.zoom(factor)
    this.wake()
  }

  /** For tests and the speed check. */
  get stats() {
    const { calls, triangles, lines, points } = this.renderer.info.render
    return { calls, triangles, lines, points }
  }

  private mark() {
    for (let i = 0; i < this.data.sizes.length; i++) {
      const on = this.hover?.kind === 'node' && this.hover.index === i
      this.nodes.set(i, 2, i === this.focus?.selected ? 1 : on ? 0.6 : 0)
    }
    this.nodes.upload()
  }

  private warmShells(energy: Float32Array | null) {
    const inside = new Float32Array(this.data.balls.length)
    if (energy) energy.forEach((e, i) => {
      const ball = this.data.ballOf[i]
      if (ball >= 0) inside[ball] = Math.max(inside[ball], e)
    })
    this.data.balls.forEach((ball, i) => {
      const base = this.focus?.balls[i] ?? (ball.quiet ? 0.45 : 1)
      const hovered = this.hover?.kind === 'ball' && this.hover.index === i ? 0.7 : 0
      this.shells.set(i, base + hovered, Math.max(0, inside[i] - 0.2) * 0.6)
    })
  }

  private show(signals: SceneSignals | null) {
    if (!signals && !this.lit) return
    const count = this.data.sizes.length
    for (let i = 0; i < count; i++) this.nodes.set(i, 0, signals ? signals.energy[i] : 0)
    for (let i = 0; i < this.data.from.length; i++) this.links.set(i, 1, signals ? signals.heat[i] : 0)
    this.pulses.set(signals && !this.reducedMotion ? signals.pulses : [])
    this.warmShells(signals ? signals.energy : null)
    this.nodes.upload()
    this.links.upload()
    this.lit = signals !== null
  }

  private draw = (now: number) => {
    this.frame = 0
    const { signals, busy } = this.events.onFrame(now)
    this.show(signals)
    const moving = this.rig.update(now)
    const { camera } = this.rig
    const distance = camera.position.distanceTo(this.rig.controls.target)
    this.uniforms.uDepth.value.set(distance * 0.75, distance * 2.1)
    const view = this.view.update(this.size, moving)
    this.nearby.update(view, (ball) => this.focus?.balls[ball] ?? 1)
    this.renderer.render(this.scene, camera)
    this.labels.place(camera, this.size.width, this.size.height, this.size.scale, this.nearby.open)
    this.events.onView(view)
    if (this.pointer) this.point()
    if (busy || moving) this.wake()
  }

  private resize() {
    const { clientWidth: width, clientHeight: height } = this.container
    if (!width || !height) return
    this.renderer.setSize(width, height)
    this.rig.resize(width, height)
    const scale = height / (2 * Math.tan((this.rig.camera.fov * Math.PI) / 360))
    this.size = { width, height, scale }
    this.uniforms.uScale.value = scale * this.renderer.getPixelRatio()
    this.wake()
  }

  private pick(event: { x: number; y: number }): Pick {
    return pickAt(this.data, this.rig.camera, (i) => this.nodes.get(i, 1), event.x, event.y, this.size, (ball) => this.nearby.open[ball] > 0.5)
  }

  private point() {
    const pick = this.pointer ? this.pick(this.pointer) : null
    if (same(pick, this.hover)) return
    this.hover = pick
    this.mark()
    this.warmShells(null)
    this.renderer.domElement.style.cursor = pick ? 'pointer' : 'grab'
    this.events.onHover(pick)
    this.wake()
  }

  private onMove = (event: PointerEvent) => {
    if (event.buttons) return
    this.pointer = { x: event.offsetX, y: event.offsetY }
    this.wake()
  }

  private onLeave = () => {
    this.pointer = null
    this.point()
  }

  private onDown = (event: PointerEvent) => {
    this.pressed = { x: event.offsetX, y: event.offsetY }
  }

  private onClick = (event: MouseEvent) => {
    if (Math.hypot(event.offsetX - this.pressed.x, event.offsetY - this.pressed.y) > 4) return // it was a drag
    this.events.onSelect(this.pick({ x: event.offsetX, y: event.offsetY }))
  }

  private onDouble = (event: MouseEvent) => this.events.onOpen(this.pick({ x: event.offsetX, y: event.offsetY }))

  dispose() {
    cancelAnimationFrame(this.frame)
    this.frame = -1
    this.observer.disconnect()
    this.rig.dispose()
    this.labels.dispose()
    this.nodes.dispose()
    this.links.dispose()
    this.scene.traverse((thing) => {
      const { geometry, material } = thing as { geometry?: { dispose(): void }; material?: { dispose(): void } }
      geometry?.dispose()
      material?.dispose()
    })
    this.renderer.dispose()
    this.renderer.domElement.remove()
  }
}
