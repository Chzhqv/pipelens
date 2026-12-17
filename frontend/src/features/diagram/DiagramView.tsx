/** The flat view: who uses whom, from top to bottom. The same content as the 3D map, for reading and for screen readers. */
import { type CSSProperties, type KeyboardEvent, useEffect, useMemo, useRef, useState } from 'react'
import { parentOf, PROJECT, sameTarget, type Target } from '../../model/target'
import { useStage } from '../../model/stage'
import { useWorkspace } from '../../model/workspace'
import { plural } from '../../shared/format'
import { cssColor, partTint } from '../../shared/palette'
import { Button, IconButton } from '../../ui/Button'
import { useKeys, useReducedMotion } from '../../ui/hooks'
import { type Arrow, drawingOf } from './boxes'
import { place, type Placed } from './place'
import { lightUp } from './runLights'
import { usePanZoom } from './usePanZoom'
import { useReport } from './useReport'
import './diagram.css'

const press = (act: () => void) => (event: KeyboardEvent) => {
  if (event.key !== 'Enter' && event.key !== ' ') return
  event.preventDefault()
  act()
}

export default function DiagramView() {
  const graph = useWorkspace((s) => s.graph)!
  const target = useWorkspace((s) => s.target)
  const look = useWorkspace((s) => s.look)
  const windows = useStage((s) => s.windows)
  const beside = useStage((s) => s.beside)
  // By key: when the parts change, they get other numbers, and the open one may be gone.
  const [openPart, setOpenPart] = useState<string | null>(null)
  // Going up to the project, with Escape or elsewhere on the page, also leaves the part here.
  if (openPart !== null && target.kind === 'project') setOpenPart(null)
  const inside = graph.partByKey.get(openPart ?? '') ?? null
  const drawing = useMemo(() => drawingOf(graph, inside, windows), [graph, inside, windows])
  const [placed, setPlaced] = useState<{ drawing: typeof drawing; at: Placed } | null>(null)
  const [hover, setHover] = useState<string | null>(null)
  const svg = useRef<SVGSVGElement>(null)
  const at = placed?.drawing === drawing ? placed.at : null
  const { view, zoom, fit, keep, onPointerDown } = usePanZoom(svg, at, useReducedMotion())
  useReport(svg, graph, drawing, at, view)

  useEffect(() => {
    let wanted = true
    void place(drawing).then((done) => wanted && setPlaced({ drawing, at: done }))
    return () => {
      wanted = false
    }
  }, [drawing])
  // What the code beside it is about stays in sight.
  useEffect(() => {
    if (at) keep(beside.flatMap((box) => at.boxes[box] ?? []))
  }, [at, beside, keep])
  useEffect(() => (svg.current && at ? lightUp(svg.current, drawing) : undefined), [at, drawing])
  const home = () => {
    look(PROJECT) // which also closes an open part
    fit()
  }
  useKeys({ '+': () => zoom(0.82), '=': () => zoom(0.82), '-': () => zoom(1.22), '0': home })

  // The box that stands for what is looked at: the target itself, or what it is inside of.
  const chosen = useMemo(() => {
    for (let t: Target = target; t.kind !== 'project' && t.kind !== 'link'; t = parentOf(graph, t)) {
      const box = drawing.boxes.find((b) => sameTarget(b.target, t))
      if (box) return box.id
    }
    return null
  }, [graph, drawing, target])
  const bright = (arrow: Arrow) => (arrow.target && sameTarget(arrow.target, target)) || arrow.from === (hover ?? chosen) || arrow.to === (hover ?? chosen)
  const focused = hover !== null || chosen !== null || target.kind === 'link'
  const near = new Set(drawing.arrows.filter(bright).flatMap((a) => [a.from, a.to]))
  const most = Math.max(1, ...drawing.arrows.map((a) => a.calls))

  return (
    <div className={`diagram${beside.length > 0 ? ' has-beside' : ''}`}>
      <div className="diagram-field">
        <svg ref={svg} tabIndex={-1} viewBox={view ? `${view.x} ${view.y} ${view.width} ${view.height}` : undefined} onPointerDown={onPointerDown} role="group" aria-label={inside === null ? 'Parts of the project and the calls between them' : `Files of ${graph.parts[inside].name}`}>
          <defs>
            <marker id="tip" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" markerUnits="userSpaceOnUse" orient="auto"><path d="M0 .8 7.2 4 0 7.2Z" /></marker>
          </defs>
          {at && drawing.arrows.map((arrow, i) => {
            const on = bright(arrow)
            const name = `${drawing.boxes.find((b) => b.id === arrow.from)?.name} uses ${drawing.boxes.find((b) => b.id === arrow.to)?.name}: ${arrow.calls ? plural(arrow.calls, 'call') : plural(arrow.imports, 'import')}`
            const go = () => arrow.target && look(arrow.target)
            return (
              <g key={arrow.id} className={`arrow${on ? ' is-on' : focused ? ' is-dim' : ''}${arrow.calls ? '' : ' is-import'}`}
                {...(arrow.target && { role: 'button', tabIndex: 0, onClick: go, onKeyDown: press(go) })} aria-label={name}>
                <path className="arrow-hit" d={at.arrows[i].path} />
                <path className="arrow-line" data-arrow d={at.arrows[i].path} markerEnd="url(#tip)" style={{ strokeWidth: 0.9 + 2.2 * Math.sqrt(arrow.calls / most) }} />
                {on && arrow.calls > 0 && <text x={at.arrows[i].x} y={at.arrows[i].y}>{arrow.calls}</text>}
              </g>
            )
          })}
          {at && drawing.boxes.map((box, i) => {
            const { x, y, width, height } = at.boxes[i]
            const open = () => {
              look(box.target)
              if (box.target.kind !== 'part' || graph.filesOfPart[box.target.index].length === 0) return
              setOpenPart(graph.parts[box.target.index].key)
              svg.current?.focus() // the pressed box goes away
            }
            return (
              <g key={box.id} data-box className={`box${box.around ? ' is-around' : ''}${box.id === chosen ? ' is-chosen' : ''}${focused && !near.has(box.id) && box.id !== chosen && box.id !== hover ? ' is-dim' : ''}`}
                style={{ '--tint': cssColor(partTint(box.part, graph.parts[box.part].kind)) } as CSSProperties} transform={`translate(${x} ${y})`}
                role="button" tabIndex={0} aria-label={`${box.name}, ${box.detail || 'part'}`} aria-pressed={box.id === chosen}
                onClick={() => look(box.target)} onDoubleClick={open} onKeyDown={(event) => (event.key === 'Enter' && event.shiftKey ? open() : press(() => look(box.target))(event))}
                onPointerEnter={() => setHover(box.id)} onPointerLeave={() => setHover(null)}
              >
                <rect width={width} height={height} rx={8} />
                {!box.list && <rect className="box-tint" width={3} height={height - 18} x={8} y={9} rx={1.5} />}
                {!box.list && <text className="box-name" x={20} y={box.around ? 21 : 22}>{box.name.length > 26 ? `${box.name.slice(0, 25)}…` : box.name}</text>}
                {!box.around && !box.list && <text className="box-detail" x={20} y={39}>{box.detail.length > 34 ? `${box.detail.slice(0, 33)}…` : box.detail}</text>}
              </g>
            )
          })}
          <g className="diagram-dots" />
        </svg>
        <div className="diagram-where" data-keep-free>
          {inside === null ? (
            <span>Callers stand above what they call. Double-click or Shift+Enter opens a part.</span>
          ) : (
            <>
              <button type="button" className="button is-solid" onClick={() => { setOpenPart(null); svg.current?.focus() }}>All parts</button>
              <span>Files of {graph.parts[inside].name}{drawing.left > 0 && `, without ${drawing.left} that are linked the least`}</span>
            </>
          )}
        </div>
        <Button look="solid" icon="fit" className="stage-home" data-keep-free title="Back to the whole diagram  (0)" onClick={home}>Whole diagram</Button>
        <div className="stage-tools" data-keep-free>
          <IconButton icon="plus" name="Zoom in" keys="+" onClick={() => zoom(0.75)} />
          <IconButton icon="minus" name="Zoom out" keys="-" onClick={() => zoom(1.33)} />
        </div>
      </div>
    </div>
  )
}
