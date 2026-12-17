/**
 * The edge type of "calls" arrows. It draws the same bezier arrow as React Flow's default
 * edge; while it is the walkthrough's active edge, a dot also travels along it (backwards
 * for a return). With reduced motion the dot is left out and only the highlight moves.
 */
import { BaseEdge, type EdgeProps, getBezierPath } from '@xyflow/react'
import { animate, motion, useMotionValue, useTransform } from 'motion/react'
import { useEffect, useRef } from 'react'
import { stopMs } from './player'
import { prefersLessMotion } from './reducedMotion'
import { useTourStore } from './tourStore'

interface Dot {
  /** Changes on every stop, so the dot starts again even on the same edge. */
  at: number
  backwards: boolean
  ms: number
}

/** `edgeIds`: the map edges this arrow draws (more than one for a merged arrow of the group view). */
function useDot(edgeIds: readonly string[]): Dot | null {
  const at = useTourStore((s) => (s.place?.activeEdge && edgeIds.includes(s.place.activeEdge) ? s.at : -1))
  const backwards = useTourStore((s) => s.place?.backwards ?? false)
  const speed = useTourStore((s) => s.speed)
  const stop = useTourStore((s) => s.place?.stop)
  if (at < 0 || !stop) return null
  return { at, backwards, ms: stopMs(stop, speed) }
}

function TravellingDot({ path, from, to, dot }: { path: string; from: [number, number]; to: [number, number]; dot: Dot }) {
  const ref = useRef<SVGPathElement>(null)
  const progress = useMotionValue(dot.backwards ? 1 : 0)
  const point = (p: number): [number, number] => {
    const element = ref.current
    // jsdom has no SVG geometry; a straight line is close enough there.
    if (!element || typeof element.getTotalLength !== 'function') {
      return [from[0] + (to[0] - from[0]) * p, from[1] + (to[1] - from[1]) * p]
    }
    const { x, y } = element.getPointAtLength(element.getTotalLength() * p)
    return [x, y]
  }
  const cx = useTransform(progress, (p) => point(p)[0])
  const cy = useTransform(progress, (p) => point(p)[1])

  useEffect(() => {
    progress.set(dot.backwards ? 1 : 0)
    // Arrive a little before the stop ends, so the box lights up while the dot is there.
    const controls = animate(progress, dot.backwards ? 0 : 1, { duration: (dot.ms * 0.8) / 1000, ease: 'easeInOut' })
    return () => controls.stop()
  }, [dot.at, dot.backwards, dot.ms, progress])

  return (
    <g className="tour-dot" data-testid="tour-dot" data-direction={dot.backwards ? 'backwards' : 'forwards'}>
      <path ref={ref} d={path} fill="none" stroke="none" />
      <motion.circle r={6} cx={cx} cy={cy} />
    </g>
  )
}

export function TourEdge(props: EdgeProps) {
  const { id, data, sourceX, sourceY, targetX, targetY, sourcePosition, targetPosition, markerEnd, markerStart, style, interactionWidth, label } = props
  const [path, labelX, labelY] = getBezierPath({ sourceX, sourceY, sourcePosition, targetX, targetY, targetPosition })
  const dot = useDot((data as { tourEdges?: string[] } | undefined)?.tourEdges ?? [id])
  const reduced = prefersLessMotion()
  return (
    <>
      <BaseEdge id={id} path={path} markerEnd={markerEnd} markerStart={markerStart} style={style} interactionWidth={interactionWidth} label={label} labelX={labelX} labelY={labelY} />
      {dot && !reduced && <TravellingDot path={path} from={[sourceX, sourceY]} to={[targetX, targetY]} dot={dot} />}
    </>
  )
}
