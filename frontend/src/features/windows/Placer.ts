/**
 * Moves the windows, outside React. While the stage moves they go along with what they belong to; when it rests they
 * glide to a better place if there is one. React says what is in them, and this finds them by their data attributes:
 *   data-box on a window, data-node when it points at one function, data-call and data-frame on the ends of a call.
 */
import { type Rect, type Spot, stageCover, type StageView } from '../../model/stage'
import { leadDown, leadOver, tether } from './lines'
import { keyOf, type Pane, readPanes } from './panes'
import { type Place, placeWindows, stackWindows } from './place'

const GLIDE_MS = 320
/** New places are looked for when the stage has been still this long, and not between two presses of a key. */
const STILL_MS = 150
/** The windows cover at most this share of the stage: the map is what they are about. */
const MOST_COVERED = 0.4
const SVG = 'http://www.w3.org/2000/svg'
const NOWHERE: Spot = { x: 60, y: 1e4, rx: 1, ry: 1 }

export class Placer {
  private reducedMotion = false
  private layer: HTMLElement | null = null
  private lines: SVGSVGElement | null = null
  private panes: Pane[] = []
  private view: StageView | null = null
  private frame = 0
  private glides = 0
  private settledFor = ''
  private seen = ''
  private wasMoving = false
  private still = 0
  /** Where each window stood, also after it has gone: in a run the same part comes back again and again. */
  private readonly stood = new Map<string, { x: number; y: number }>()
  /** The stage and the windows for which there was too little room. */
  private tightFor = ''

  attach(layer: HTMLElement | null, lines: SVGSVGElement | null) {
    this.layer = layer
    this.lines = lines
    if (layer) return
    cancelAnimationFrame(this.frame)
    clearTimeout(this.still)
    this.frame = 0
    this.settledFor = this.seen = ''
    this.panes = []
    stageCover.tell({ rects: [], named: [] })
  }

  /** The content changed: measure again, once, before the next frame. */
  changed = (reducedMotion = this.reducedMotion) => {
    this.reducedMotion = reducedMotion
    this.settledFor = ''
    this.wake()
  }

  look = (view: StageView | null) => {
    this.view = view
    if (!view) return
    const sign = this.sign(view)
    if (sign === this.seen) {
      // A movement ends slowly: the last of it is less than a pixel, and then it is over.
      if (this.wasMoving && !view.moving) this.paint()
      this.wasMoving = view.moving
      return
    }
    this.seen = sign
    this.wasMoving = view.moving
    clearTimeout(this.still)
    if (this.settledFor === '') return this.wake() // nothing has a place yet
    this.paint()
    this.still = window.setTimeout(() => {
      if (this.view && this.settledFor !== this.sign(this.view)) this.changed()
    }, STILL_MS)
  }

  private wake() {
    if (this.frame === 0) this.frame = requestAnimationFrame(this.tick)
  }

  /** What the places depend on. Less than a pixel is no change. */
  private sign(view: StageView): string {
    return `${view.width} ${view.height} ${view.spots.map((s) => `${Math.round(s.x)},${Math.round(s.y)},${Math.round(s.rx)}`).join(' ')}`
  }

  private tick = (now: number) => {
    this.frame = 0
    const { view, layer } = this
    if (!view || !layer) return
    if (this.settledFor === '') {
      this.panes = readPanes(layer, this.panes)
      this.settle(now)
      this.settledFor = this.sign(view)
    }
    this.paint(now)
    if (now - this.glides < GLIDE_MS) this.wake()
  }

  /** A box larger than the stage is no place to stand beside: then the window goes to its function. */
  private spotOf(pane: Pane): Spot {
    const view = this.view!
    const box = view.spots[pane.box] ?? null
    const tooLarge = !box || Math.max(box.rx, box.ry) > Math.min(view.width, view.height) * 0.42
    if (pane.node >= 0 && tooLarge) {
      const spot = view.spotOf(pane.node)
      if (spot) return { ...spot, rx: Math.max(spot.rx, 70), ry: Math.max(spot.ry, 46) }
    }
    return box ?? { ...NOWHERE, y: view.height }
  }

  /** What a window goes along with when the stage moves. In a place of its own it stays where it is. */
  private anchorOf(pane: Pane): { x: number; y: number } {
    return this.besides(pane) ? this.view!.beside! : this.spotOf(pane)
  }

  private besides = (pane: Pane) => this.view!.beside !== undefined && !pane.docked

  private settle(now: number) {
    const view = this.view!
    const held = now - this.glides < GLIDE_MS ? this.way(now) : 1
    for (const pane of this.panes) {
      pane.fromX = pane.fromX + (pane.x - pane.fromX) * held
      pane.fromY = pane.fromY + (pane.y - pane.fromY) * held
      const spot = this.spotOf(pane)
      const away = spot.x < -spot.rx || spot.y < -spot.ry || spot.x > view.width + spot.rx || spot.y > view.height + spot.ry
      if (this.besides(pane)) continue
      // A list about something that is out of the picture; and while the view still makes room, all that stand beside it.
      pane.hidden = !pane.docked && ((pane.node < 0 && away) || this.layer!.classList.contains('is-beside'))
    }
    // Once tight, it stays so for these windows on a stage of this size: they should not change whenever the map turns.
    const case_ = `${view.width} ${view.height} ${this.panes.map(keyOf).join(' ')}`
    const tight = this.tightFor === case_
    this.layer!.classList.toggle('is-tight', tight)
    if (tight) this.resize()
    if (this.covers() > MOST_COVERED || this.arrange().some((place) => place.crowded)) {
      this.tightFor = case_
      this.layer!.classList.add('is-tight')
      this.resize()
    }
    // Still no room: those that matter least give way. The smallest boxes, and in a run the oldest calls. Code may lie
    // over a ball, a list may not: without it the ball shows its name.
    const gone: Pane[] = []
    for (let shown = this.shown(); shown.length > 1; shown = this.shown()) {
      const places = this.arrange()
      const full = this.covers() > MOST_COVERED || shown.some((pane, i) => pane.node >= 0 && places[i].crowded)
      const least = shown.filter((pane, i) => full || places[i].crowded || (places[i].hides && pane.node < 0)).sort((a, b) => a.rank - b.rank)[0]
      if (!least) break
      least.hidden = true
      gone.push(least)
    }
    // The others have moved: perhaps there is room now for one that had to go.
    for (const pane of gone.reverse()) {
      pane.hidden = false
      const places = this.arrange()
      const fits = this.covers() <= MOST_COVERED && !places.some((place, i) => place.crowded || (place.hides && this.shown()[i].node < 0))
      if (!fits) pane.hidden = true
    }
    if (gone.some((pane) => pane.hidden)) this.arrange()
    const shown = this.shown()
    stageCover.tell({ rects: shown.map((pane) => this.rectOf(pane, 1)), named: shown.map((pane) => pane.box) })
    this.glides = this.reducedMotion ? -GLIDE_MS : now
  }

  private covers(): number {
    return this.shown().reduce((sum, pane) => sum + (this.besides(pane) ? 0 : pane.width * pane.height), 0) / (this.view!.width * this.view!.height)
  }

  private resize() {
    for (const pane of this.panes) [pane.width, pane.height] = [pane.element.offsetWidth, pane.element.offsetHeight]
  }

  /** The windows that need a place. */
  private shown = () => this.panes.filter((pane) => !pane.hidden && !pane.docked)

  private arrange(): Place[] {
    const view = this.view!
    const panes = this.shown()
    if (view.beside) return this.put(panes, stackWindows(panes, view.beside))
    const eyes = panes.flatMap((pane) => (pane.node >= 0 ? (view.spotOf(pane.node) ?? []) : []))
    const { taken, quiet } = this.surroundings()
    return this.put(panes, placeWindows(
      panes.map((pane) => ({ spot: this.spotOf(pane), width: pane.width, height: pane.height, was: this.stood.get(keyOf(pane)) ?? null })),
      {
        width: view.width, height: view.height,
        boxes: view.spots.map((spot, i) => ({ spot, weight: quiet.has(i) ? 0.25 : 1 })),
        taken: [...taken, ...eyes.map((spot) => ({ x: spot.x - spot.rx - 14, y: spot.y - spot.ry - 24, width: spot.rx * 2 + 28, height: spot.ry * 2 + 38 }))],
      },
    ))
  }

  private put(panes: Pane[], places: Place[]): Place[] {
    places.forEach(({ x, y }, i) => {
      const pane = panes[i]
      const anchor = this.anchorOf(pane)
      ;[pane.x, pane.y] = [x - anchor.x, y - anchor.y]
      if (!pane.placed) [pane.fromX, pane.fromY] = [pane.x, pane.y]
      this.stood.set(keyOf(pane), { x: pane.x, y: pane.y })
    })
    return places
  }

  /** The buttons of the stage, and the boxes that matter less. */
  private surroundings(): { taken: Rect[]; quiet: Set<number> } {
    const stage = this.layer!.getBoundingClientRect()
    const tools = [...(this.layer!.parentElement?.querySelectorAll('[data-keep-free]') ?? [])].map((element) => {
      const { left, top, width, height } = element.getBoundingClientRect()
      return { x: left - stage.left, y: top - stage.top, width, height }
    })
    return { taken: tools, quiet: new Set((this.layer!.dataset.quiet ?? '').split(' ').filter(Boolean).map(Number)) }
  }

  private way(now: number): number {
    const t = Math.min(1, Math.max(0, (now - this.glides) / GLIDE_MS))
    return 1 - (1 - t) ** 3
  }

  private get zoom() {
    return this.view!.zoom ?? 1
  }

  private rectOf(pane: Pane, way: number): Rect {
    const view = this.view!
    const spot = this.anchorOf(pane)
    if (pane.docked) {
      const [width, height] = [pane.width * this.zoom, pane.height * this.zoom]
      return { x: spot.x - width / 2, y: spot.y - height / 2, width, height }
    }
    const x = spot.x + pane.fromX + (pane.x - pane.fromX) * way
    const y = spot.y + pane.fromY + (pane.y - pane.fromY) * way
    return {
      x: Math.max(8, Math.min(view.width - pane.width - 8, x)), y: Math.max(8, Math.min(view.height - pane.height - 8, y)),
      width: pane.width, height: pane.height,
    }
  }

  private paint(now = performance.now()) {
    if (!this.lines || !this.view) return
    const way = this.way(now)
    const rects = this.panes.map((pane) => this.rectOf(pane, way))
    const rests = way === 1 && !this.view.moving
    this.layer?.classList.toggle('is-moving', !rests)
    const docks = this.layer?.querySelector<HTMLElement>('.windows-docked')
    const { field } = this.view
    if (docks) [docks.style.width, docks.style.height] = field ? [`${field.width}px`, `${field.height}px`] : ['', '']
    this.panes.forEach((pane, i) => {
      const { style } = pane.element
      style.visibility = pane.hidden ? 'hidden' : 'visible'
      // At rest on whole pixels: between them, text is blurred.
      const [x, y] = rests ? [Math.round(rects[i].x), Math.round(rects[i].y)] : [rects[i].x.toFixed(1), rects[i].y.toFixed(1)]
      style.transform = `translate(${x}px, ${y}px)${pane.docked ? ` scale(${this.zoom.toFixed(3)})` : ''}`
      if (!pane.placed) pane.element.dataset.placed = '' // an attribute React does not know, so it leaves it alone
      pane.placed = true
    })
    this.draw(rects)
  }

  /** The thin line from each window to what it belongs to, and the bright one from a call to the code it goes to. */
  private draw(rects: Rect[]) {
    const wanted: Array<{ look: string; tint: string; d: string }> = []
    const ends = new Map<string, { x: number; y: number; pane: number }>()
    const open = rects.filter((_, i) => !this.panes[i].hidden && !this.panes[i].docked)
    this.panes.forEach((pane, i) => {
      if (pane.hidden || pane.docked) return
      for (const [name, at] of pane.ends) ends.set(name, { x: rects[i].x + at.x, y: rects[i].y + at.y, pane: i })
      const to = pane.node >= 0 ? (this.view!.spotOf(pane.node) ?? this.view!.spots[pane.box]) : this.view!.spots[pane.box]
      if (to) wanted.push({ look: 'tether', tint: pane.element.style.getPropertyValue('--tint'), d: tether(rects[i], to) })
    })
    for (const [name, from] of ends) {
      const next = name.startsWith('call ') ? ends.get(`frame ${Number(name.slice(5)) + 1}`) : undefined
      if (next) wanted.push({ look: 'lead', tint: '', d: from.pane === next.pane ? leadDown(from, next) : leadOver(from, next, rects[from.pane], rects[next.pane], open, this.view!.width) })
    }
    while (this.lines!.childElementCount < wanted.length) this.lines!.append(document.createElementNS(SVG, 'path'))
    ;[...this.lines!.children].forEach((path, i) => {
      const line = wanted[i]
      path.setAttribute('class', line?.look ?? '')
      path.setAttribute('d', line?.d ?? '')
      ;(path as SVGPathElement).style.setProperty('--tint', line?.tint ?? '')
    })
  }
}
