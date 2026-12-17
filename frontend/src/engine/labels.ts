/** Names over the map. They are HTML, so they stay sharp; only those that fit are shown, the important ones first. */
import { type Camera, Vector3 } from 'three'
import type { SceneData, SceneFocus } from './types'

interface Label {
  element: HTMLElement
  at: Vector3
  /** Pixels the label sits above its point, from the point's size in space. */
  lift: number
  /** Where it goes when the place above is taken: below the ball, for parts. */
  below: Vector3 | null
  priority: number
  width: number
  height: number
  node: number
  /** The ball that must be open for it to show, or -1. */
  inside: number
}

interface Box {
  left: number
  top: number
  right: number
  bottom: number
}

const overlaps = (a: Box, b: Box) => a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top

export class Labels {
  private readonly layer: HTMLElement
  private readonly data: SceneData
  private balls: Label[] = []
  private groups: Label[] = []
  private names: Label[] = []
  private covered: Box[] = []
  private named = new Set<number>()
  private readonly point = new Vector3()

  constructor(container: HTMLElement, data: SceneData) {
    this.data = data
    this.layer = document.createElement('div')
    this.layer.className = 'map-labels'
    this.layer.setAttribute('aria-hidden', 'true') // the explorer and the inspector say the same, in order
    container.append(this.layer)
    this.balls = data.balls.map((ball) => {
      const element = this.make(`map-label map-label-part${ball.quiet ? ' is-quiet' : ''}`, ball.label, ball.detail)
      element.style.setProperty('--tint', `rgb(${ball.tint.map((c) => Math.round(c * 255)).join(' ')})`)
      return this.measure({ element, at: new Vector3(ball.x, ball.y + ball.radius, ball.z), lift: 0, below: new Vector3(ball.x, ball.y - ball.radius, ball.z), priority: (ball.quiet ? 0 : 1000) + ball.radius, width: 0, height: 0, node: -1, inside: -1 })
    })
    this.groups = data.groups.map((group) => {
      const element = this.make('map-label map-label-group', group.label, group.detail)
      element.style.setProperty('--tint', `rgb(${data.balls[group.ball].tint.map((c) => Math.round(c * 255)).join(' ')})`)
      return this.measure({ element, at: new Vector3(group.x, group.y + group.radius, group.z), lift: 0, below: new Vector3(group.x, group.y - group.radius, group.z), priority: 2000 + group.radius, width: 0, height: 0, node: -1, inside: group.ball })
    })
  }

  private make(className: string, text: string, detail?: string): HTMLElement {
    const element = document.createElement('div')
    element.className = className
    const name = document.createElement('span')
    name.textContent = text
    element.append(name)
    if (detail) {
      const small = document.createElement('small')
      small.textContent = detail
      element.append(small)
    }
    this.layer.append(element)
    return element
  }

  private measure(label: Label): Label {
    label.width = label.element.offsetWidth
    label.height = label.element.offsetHeight
    return label
  }

  /** Which functions are named. The balls' labels step back when one of them is looked at. */
  focus(focus: SceneFocus) {
    for (const label of this.names) label.element.remove()
    this.names = focus.named.map((node, rank) => {
      const strong = node === focus.selected
      const element = this.make(`map-label map-label-name${strong ? ' is-selected' : ''}`, this.data.nameOf(node))
      const at = new Vector3().fromArray(this.data.nodes, node * 3)
      return this.measure({ element, at, lift: this.data.sizes[node] * (strong ? 1.75 : 1), below: null, priority: strong ? 5000 : 900 - rank, width: 0, height: 0, node, inside: -1 })
    })
    this.balls.forEach((label, i) => label.element.classList.toggle('is-back', focus.balls[i] < 0.4))
  }

  /** What lies over the map, and the balls that have their name there. */
  cover(rects: Array<{ x: number; y: number; width: number; height: number }>, named: number[]) {
    this.covered = rects.map(({ x, y, width, height }) => ({ left: x, top: y, right: x + width, bottom: y + height }))
    this.named = new Set(named)
  }

  /** `open`: for each ball, how far it is open. The names of its groups take over from its own. */
  place(camera: Camera, width: number, height: number, scale: number, open: ArrayLike<number>) {
    const taken = [...this.covered]
    const free = [
      ...this.balls.filter((_, i) => !this.named.has(i)),
      ...this.groups.filter((label) => open[label.inside] > 0),
    ]
    for (const label of [...this.balls, ...this.groups]) if (!free.includes(label)) label.element.style.visibility = 'hidden'
    for (const label of this.groups) if (open[label.inside] > 0) label.element.style.opacity = open[label.inside].toFixed(2)
    const all = [...this.names, ...free].sort((a, b) => b.priority - a.priority)
    for (const label of all) {
      const spot = this.spot(label, label.at, camera, width, height, scale, taken) ?? (label.below && this.spot(label, label.below, camera, width, height, scale, taken))
      label.element.style.visibility = spot ? 'visible' : 'hidden'
      if (!spot) continue
      taken.push(spot)
      label.element.style.transform = `translate(${Math.round(spot.left + 3)}px, ${Math.round(spot.top)}px)`
    }
  }

  /** The label's box on the screen at that point, or null when it is out of view or the place is taken. */
  private spot(label: Label, at: Vector3, camera: Camera, width: number, height: number, scale: number, taken: Box[]): Box | null {
    this.point.copy(at).applyMatrix4(camera.matrixWorldInverse)
    const depth = -this.point.z
    if (depth <= 1) return null
    this.point.applyMatrix4(camera.projectionMatrix)
    const x = (this.point.x * 0.5 + 0.5) * width
    const under = at === label.below
    const bottom = (0.5 - this.point.y * 0.5) * height - (label.lift * scale) / depth + (under ? label.height + 5 : -7)
    const box = { left: x - label.width / 2 - 3, right: x + label.width / 2 + 3, top: bottom - label.height, bottom }
    const seen = box.right > 0 && box.left < width && box.top >= 0 && box.top < height
    return seen && !taken.some((other) => overlaps(box, other)) ? box : null
  }

  dispose() {
    this.layer.remove()
  }
}
