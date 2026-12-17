/** The 3D map on the stage: turns the project into a scene, and keeps it in step with what is looked at and the run. */
import { useEffect, useRef, useState } from 'react'
import { MapScene } from '../../engine/MapScene'
import type { Pick } from '../../engine/types'
import type { Graph } from '../../model/graph'
import { functionsIn, parentOf, PROJECT, type Target } from '../../model/target'
import { clock, followsRun, useRun } from '../../model/run'
import { setStage, stageCover, stageView } from '../../model/stage'
import { useWorkspace } from '../../model/workspace'
import { Button, IconButton } from '../../ui/Button'
import { useKeys, useReducedMotion } from '../../ui/hooks'
import { HoverCard } from './HoverCard'
import { sceneData, sceneFocus, stagePlan } from './scene'
import './map.css'

/** A group that is one file stands for the file, any other for its part. */
function targetOf(graph: Graph, pick: Pick): Target {
  if (!pick) return PROJECT
  if (pick.kind !== 'group') return { kind: pick.kind === 'node' ? 'function' : 'part', index: pick.index }
  const { file, part } = graph.groups.list[pick.index]
  return file === null ? { kind: 'part', index: part } : { kind: 'file', index: file }
}
const functionsAt = (graph: Graph, pick: Pick) => (pick?.kind === 'group' ? graph.groups.list[pick.index].functions : functionsIn(graph, targetOf(graph, pick)))
const TURNS: Record<string, [number, number]> = { ArrowLeft: [-0.14, 0], ArrowRight: [0.14, 0], ArrowUp: [0, 0.1], ArrowDown: [0, -0.1] }

export default function MapView() {
  const graph = useWorkspace((s) => s.graph)!
  const layout = useWorkspace((s) => s.layout)
  const layoutFailed = useWorkspace((s) => s.layoutFailed)
  const target = useWorkspace((s) => s.target)
  const script = useRun((s) => s.script)
  const shown = useRun((s) => s.shown)
  const onRun = useRun((s) => followsRun(s, target))
  const box = useRef<HTMLDivElement>(null)
  const scene = useRef<MapScene | null>(null)
  /** The next flight also turns the map to how it stood at first. */
  const turnBack = useRef(false)
  const [hover, setHover] = useState<Pick>(null)
  const [failed, setFailed] = useState(false)
  const reduced = useReducedMotion()

  useEffect(() => {
    if (!layout || !box.current) return
    const { look } = useWorkspace.getState()
    let made: MapScene
    try {
      made = new MapScene(box.current, sceneData(graph, layout), {
        onHover: setHover,
        onSelect: (pick) => look(targetOf(graph, pick)),
        onOpen: (pick) => pick && made.lookAt(functionsAt(graph, pick)),
        onFrame: () => {
          const { player } = useRun.getState()
          return { signals: player ? player.at(clock.time) : null, busy: clock.playing }
        },
        onView: (view) => stageView.tell(view),
      })
    } catch {
      setFailed(true) // no WebGL here
      return
    }
    scene.current = made
    const ends = [clock.subscribe(made.wake), stageCover.listen(({ rects, named }) => made.cover(rects, named)), setStage(stagePlan(graph))]
    made.cover(stageCover.last.rects, stageCover.last.named)
    return () => {
      for (const end of ends) end()
      scene.current = null
      made.dispose()
    }
  }, [graph, layout])

  useEffect(() => {
    if (scene.current) scene.current.reducedMotion = reduced
  }, [reduced, layout])

  useEffect(() => {
    scene.current?.setFocus(sceneFocus(graph, target, onRun ? script : null))
  }, [graph, layout, target, script, onRun])

  // The view moves when something else is looked at. From call to call of a run it stays where it is, as long as the
  // function can be seen: the windows show the code.
  useEffect(() => {
    if (followsRun(useRun.getState(), target) && target.kind === 'function') {
      if (!scene.current?.sees(target.index)) scene.current?.lookAt(null)
    } else if (target.kind === 'function') {
      const file = functionsIn(graph, parentOf(graph, target))
      scene.current?.lookAt(file, { around: target.index })
    } else scene.current?.lookAt(target.kind === 'project' ? null : functionsIn(graph, target), { reset: turnBack.current })
    turnBack.current = false
  }, [graph, layout, target])

  // A run that starts while one place is looked at closely goes through other places too.
  useEffect(() => {
    if (shown && useWorkspace.getState().target.kind !== 'project') scene.current?.lookAt(null)
  }, [shown])

  const home = () => {
    if (target.kind === 'project') return scene.current?.lookAt(null, { reset: true })
    turnBack.current = true
    useWorkspace.getState().look(PROJECT)
  }

  const onKeyDown = (event: React.KeyboardEvent) => {
    const turn = TURNS[event.key]
    if (!turn) return
    scene.current?.turn(...turn)
    event.preventDefault()
  }
  const zoom = (factor: number) => () => scene.current?.zoom(factor)
  useKeys({ '+': zoom(0.82), '=': zoom(0.82), '-': zoom(1.22), '0': home })

  if (failed || layoutFailed) {
    return (
      <div className="map-none">
        <p>{failed ? 'This browser cannot draw in 3D (WebGL is off or missing).' : 'The 3D map of this project could not be worked out. The other views still work.'}</p>
        <button type="button" className="button is-solid" onClick={() => useWorkspace.getState().show('diagram')}>Open the flat diagram</button>
      </div>
    )
  }
  return (
    <div className="map" onKeyDown={onKeyDown}>
      <div className="map-canvas" ref={box} tabIndex={0} role="group" aria-label="3D map. Arrow keys turn it, plus and minus zoom." />
      {!layout && <p className="map-wait" role="status">Placing {graph.functions.length.toLocaleString('en')} functions…</p>}
      {hover && <HoverCard graph={graph} pick={hover} />}
      <Button look="solid" icon="fit" className="stage-home" data-keep-free title="Turn the map back to how it stood at first, with everything visible  (0)" onClick={home}>Whole map</Button>
      <div className="stage-tools" data-keep-free>
        <IconButton icon="plus" name="Zoom in" keys="+" onClick={() => scene.current?.zoom(0.75)} />
        <IconButton icon="minus" name="Zoom out" keys="-" onClick={() => scene.current?.zoom(1.33)} />
      </div>
    </div>
  )
}
