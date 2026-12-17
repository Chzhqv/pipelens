/**
 * The windows over the stage, the same on the 3D map and on the diagram: what most code of a part goes through, or,
 * for a run and for a chosen function, the code itself, from call to call. Which views there are, they do not know:
 * a view reports its boxes to `model/stage.ts`.
 */
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { follow, type Frame, framesOfRun, trailTo } from '../../model/chain'
import type { Graph } from '../../model/graph'
import { LIST_ROWS } from '../../model/hubs'
import { followsRun, useRun } from '../../model/run'
import type { RunScript } from '../../model/script'
import { codeOf } from '../../model/source'
import { setBeside, type StagePlan, stageView, toggleWindows, useStage } from '../../model/stage'
import { parentOf, sameTarget, type Target, targetName } from '../../model/target'
import { useWorkspace } from '../../model/workspace'
import { cssColor, partTint } from '../../shared/palette'
import { IconButton } from '../../ui/Button'
import { useKeys, useReducedMotion } from '../../ui/hooks'
import { ChainWindow } from './ChainWindow'
import { ListWindow } from './ListWindow'
import { Placer } from './Placer'
import { scrollCode } from './scroll'
import { guardWheel } from './wheel'
import '../../ui/snippet.css'
import './windows.css'

const ROWS_ALONE = 8
const FETCHED_AHEAD = 40

/** The open calls, or between two of them the last ones that were open. */
function framesAt(graph: Graph, script: RunScript, step: number): Frame[] {
  for (let at = step; at >= 0; at--) {
    const frames = framesOfRun(graph, script, at)
    if (frames.length > 0) return frames
  }
  return []
}

/** The way a person went from function to function, kept while they go on. */
function useTrail(graph: Graph, target: Target) {
  const [trail, setTrail] = useState<Frame[]>([])
  const [seen, setSeen] = useState<Target | null>(null)
  if (seen !== target) {
    setSeen(target)
    setTrail(target.kind === 'function' ? trailTo(graph, trail, target.index) : [])
  }
  return [trail, setTrail] as const
}

/** The boxes that get a list: all that matter for the project, else the one that holds what is looked at. */
function listed(graph: Graph, plan: StagePlan, target: Target): number[] {
  const all = plan.boxes.map((_, i) => i)
  const size = (i: number) => (plan.boxes[i].target.kind === 'part' ? graph.parts[(plan.boxes[i].target as { index: number }).index].counts.functions : 0)
  if (target.kind === 'project') return all.filter((i) => !plan.boxes[i].quiet).sort((a, b) => size(b) - size(a))
  if (target.kind === 'link') {
    const { source, target: end } = graph.partLinks[target.index]
    return all.filter((i) => [source, end].some((key) => sameTarget(plan.boxes[i].target, { kind: 'part', index: graph.partByKey.get(key) ?? -1 })))
  }
  for (let at: Target = target; at.kind !== 'project'; at = parentOf(graph, at)) {
    const here = at
    const found = all.find((i) => sameTarget(plan.boxes[i].target, here))
    if (found !== undefined) return [found]
  }
  return []
}

function Panes({ graph, plan }: { graph: Graph; plan: StagePlan }) {
  const target = useWorkspace((s) => s.target)
  const look = useWorkspace((s) => s.look)
  const script = useRun((s) => s.script)
  const seenWith = useRun((s) => s.seenWith)
  const step = useRun((s) => s.step)
  const [trail, setTrail] = useTrail(graph, target)
  const [placer] = useState(() => new Placer())
  const layer = useRef<HTMLDivElement>(null)
  const lines = useRef<SVGSVGElement>(null)
  const reduced = useReducedMotion()
  const onRun = followsRun({ script, seenWith }, target)
  const frames = useMemo(() => (onRun ? framesAt(graph, script!, step) : trail), [graph, onRun, script, step, trail])

  useLayoutEffect(() => {
    placer.attach(layer.current, lines.current)
    const stop = stageView.listen(placer.look)
    placer.look(stageView.last)
    return () => {
      stop()
      placer.attach(null, null)
    }
  }, [placer, plan])
  useLayoutEffect(() => {
    placer.changed(reduced)
  })
  useEffect(() => guardWheel(layer.current!, scrollCode), [])
  // The code of the calls to come, so that it is there when the run is.
  useEffect(() => {
    for (const { node } of script?.steps.slice(Math.max(0, step), step + FETCHED_AHEAD) ?? []) void codeOf(graph, node).promise.catch(() => {})
  }, [graph, script, step])

  const colorOf = (box: number) => {
    const { target: its } = plan.boxes[box]
    const part = its.kind === 'part' ? its.index : its.kind === 'file' ? graph.files[its.index].part : -1
    return cssColor(partTint(part, graph.parts[part]?.kind ?? ''))
  }
  const go = (at: number, to: number, line: number) => {
    setTrail(follow(frames, at, to, line))
    look({ kind: 'function', index: to })
  }
  // Beside the view the code reads from top to bottom, one window after the other. Over it, each part has one window.
  const chained: Array<{ id: string; box: number; its: Array<{ at: number; frame: Frame }> }> = []
  frames.forEach((frame, at) => {
    const box = plan.boxOf[frame.node] ?? -1
    const open = plan.beside ? chained.slice(-1) : chained
    const same = open.find((one) => one.box === box)
    if (same) same.its.push({ at, frame })
    else chained.push({ id: `chain ${box}${plan.beside ? ` ${chained.length}` : ''}`, box, its: [{ at, frame }] })
  })
  // A box that has room for its list always shows it. Other lists make way for the code.
  const chosen = listed(graph, plan, target)
  const docked = plan.boxes.flatMap((box, i) => (box.docked ? [i] : []))
  const loose = onRun || frames.length > 0 ? [] : chosen.filter((i) => !plan.boxes[i].docked)
  const beside = plan.beside ? [...loose, ...chained.map((one) => one.box)] : []
  useLayoutEffect(() => setBeside(beside))
  useLayoutEffect(() => () => setBeside([]), [])
  const list = (box: number, i: number) => {
    const { target: its } = plan.boxes[box]
    const id = `list ${its.kind} ${(its as { index: number }).index}`
    return <ListWindow key={id} id={id} rank={-i} graph={graph} box={box} target={its} tint={colorOf(box)} look={look}
      docked={plan.boxes[box].docked === true} rows={docked.length === 0 && loose.length === 1 ? ROWS_ALONE : LIST_ROWS} dim={target.kind !== 'project' && !onRun && chosen.length > 0 && !chosen.includes(box)} />
  }
  return (
    <div className={`windows${plan.beside ? ' is-beside' : ''}`} ref={layer} data-quiet={plan.boxes.flatMap((box, i) => (box.quiet ? [i] : [])).join(' ')}>
      <svg ref={lines} aria-hidden="true" className={onRun ? 'is-run' : undefined} />
      <div className="windows-docked">{docked.map(list)}</div>
      {loose.map(list)}
      {chained.map(({ id, box, its }) => (
        <ChainWindow
          key={id} id={id} graph={graph} box={box} tint={box < 0 ? 'var(--text-3)' : colorOf(box)} name={box < 0 ? 'not on this view' : targetName(graph, plan.boxes[box].target)}
          frames={its} last={frames.length - 1} onRun={onRun} follow={go} look={(index) => look({ kind: 'function', index })} changed={placer.changed}
        />
      ))}
    </div>
  )
}

export default function Windows() {
  const graph = useWorkspace((s) => s.graph)
  const plan = useStage((s) => s.plan)
  const on = useStage((s) => s.windows)
  useKeys({ w: toggleWindows })
  if (!graph || !plan) return null
  return (
    <>
      {on && <Panes graph={graph} plan={plan} />}
      <IconButton className="windows-switch" data-keep-free icon="windows" name={on ? 'Hide the windows' : 'Show the windows'} keys="w" on={on} aria-pressed={on} onClick={toggleWindows} />
    </>
  )
}
