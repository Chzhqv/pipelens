/** Shows a run on the diagram: lit boxes, warm arrows, and dots that travel. Writes to the page directly, not through React. */
import { clock, useRun } from '../../model/run'
import type { Drawing } from './boxes'

const DOTS = 24

export function lightUp(svg: SVGSVGElement, drawing: Drawing): () => void {
  const boxes = [...svg.querySelectorAll<SVGElement>('[data-box]')]
  const arrows = [...svg.querySelectorAll<SVGPathElement>('[data-arrow]')]
  const layer = svg.querySelector<SVGGElement>('.diagram-dots')
  if (!layer) return () => {}
  const dots = Array.from({ length: DOTS }, () => {
    const dot = document.createElementNS('http://www.w3.org/2000/svg', 'circle')
    dot.setAttribute('r', '4')
    dot.style.display = 'none'
    layer.append(dot)
    return dot
  })
  const byEnds = new Map(drawing.arrows.map((arrow, i) => [`${arrow.from}>${arrow.to}`, i]))
  const still = window.matchMedia?.('(prefers-reduced-motion: reduce)')

  const show = () => {
    const { player } = useRun.getState()
    svg.classList.toggle('has-run', player !== null)
    if (!player) return dots.forEach((dot) => (dot.style.display = 'none'))
    const { energy, heat, pulses } = player.at(clock.time)
    const boxEnergy = new Float32Array(boxes.length)
    energy.forEach((e, f) => {
      const box = drawing.boxOf[f]
      if (box >= 0) boxEnergy[box] = Math.max(boxEnergy[box], e)
    })
    const arrowHeat = new Float32Array(arrows.length)
    heat.forEach((h, link) => {
      const arrow = drawing.arrowOf[link]
      if (arrow >= 0) arrowHeat[arrow] = Math.max(arrowHeat[arrow], h)
    })
    boxes.forEach((box, i) => box.style.setProperty('--energy', boxEnergy[i].toFixed(3)))
    arrows.forEach((arrow, i) => arrow.style.setProperty('--heat', arrowHeat[i].toFixed(3)))
    let used = 0
    for (const pulse of still?.matches ? [] : pulses) {
      const [a, b] = [drawing.boxOf[pulse.from], drawing.boxOf[pulse.to]]
      if (a < 0 || b < 0 || a === b || used >= DOTS) continue
      const back = pulse.kind !== 'call'
      const [from, to] = back ? [b, a] : [a, b]
      const index = byEnds.get(`${drawing.boxes[from].id}>${drawing.boxes[to].id}`)
      if (index === undefined) continue
      const path = arrows[index]
      const point = path.getPointAtLength(path.getTotalLength() * (back ? 1 - pulse.along : pulse.along))
      const dot = dots[used++]
      dot.style.display = ''
      dot.style.opacity = `${pulse.strength}`
      dot.setAttribute('cx', `${point.x}`)
      dot.setAttribute('cy', `${point.y}`)
    }
    for (let i = used; i < DOTS; i++) dots[i].style.display = 'none'
  }
  show()
  const stops = [clock.subscribe(show), useRun.subscribe((now, before) => now.player !== before.player && show())]
  return () => {
    stops.forEach((stop) => stop())
    dots.forEach((dot) => dot.remove())
  }
}
