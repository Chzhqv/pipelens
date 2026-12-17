/** Tells the stage where the boxes of the diagram are on the screen, whenever the view moves. */
import { type RefObject, useEffect, useLayoutEffect } from 'react'
import type { Graph } from '../../model/graph'
import { setStage, type Spot, stageView } from '../../model/stage'
import { type Drawing, stagePlan } from './boxes'
import type { Placed } from './place'
import type { ViewBox } from './usePanZoom'

const RESTS_AFTER_MS = 140
/** Left of the windows beside the drawing: room for the lines from call to call. */
const LEADS = 40
const BELOW_SWITCH = 48
const EDGE = 8

export function useReport(svg: RefObject<SVGSVGElement | null>, graph: Graph, drawing: Drawing, at: Placed | null, view: ViewBox | null) {
  useLayoutEffect(() => (at ? setStage(stagePlan(graph, drawing)) : undefined), [graph, drawing, at])
  useEffect(() => {
    const element = svg.current
    if (!element || !at || !view) return
    const { clientWidth: width, clientHeight: height } = element
    const scale = Math.min(width / view.width, height / view.height)
    // The drawing keeps its shape: what is left over is the same on both sides.
    const [left, top] = [(width - view.width * scale) / 2, (height - view.height * scale) / 2]
    const spots = at.boxes.map((box): Spot => ({
      x: left + (box.x + box.width / 2 - view.x) * scale, y: top + (box.y + box.height / 2 - view.y) * scale, rx: (box.width / 2) * scale, ry: (box.height / 2) * scale,
    }))
    const field = element.parentElement!
    const whole = field.parentElement!
    const [wide, high] = [whole.clientWidth, whole.clientHeight]
    const beside = field.clientWidth < wide ? { x: width + LEADS, y: BELOW_SWITCH, width: wide - width - LEADS - EDGE, height: high - BELOW_SWITCH - EDGE }
      : field.clientHeight < high ? { x: LEADS, y: height + EDGE, width: wide - LEADS - EDGE, height: high - height - EDGE * 2 } : undefined
    const tell = (moving: boolean) => stageView.tell({ width: wide, height: high, beside, field: beside && { width, height }, spots, spotOf: (f) => spots[drawing.boxOf[f]] ?? null, zoom: scale, moving })
    tell(true)
    const rest = setTimeout(() => tell(false), RESTS_AFTER_MS)
    return () => clearTimeout(rest)
  }, [svg, drawing, at, view])
}
