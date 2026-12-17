/** The 3D map on the stage: turns the project into a scene, and keeps it in step with what is looked at and the run. */
import { useEffect, useRef, useState } from 'react'
import { MapScene } from '../../engine/MapScene'
import type { Pick } from '../../engine/types'
import { functionsIn, parentOf, type Target } from '../../model/target'
import { clock, useRun } from '../../model/run'
import { useWorkspace } from '../../model/workspace'
import { IconButton } from '../../ui/Button'
import { useKeys, useReducedMotion } from '../../ui/hooks'
import { HoverCard } from './HoverCard'
import { sceneData, sceneFocus } from './scene'
import './map.css'

const targetOf = (pick: Pick): Target => (pick ? { kind: pick.kind === 'node' ? 'function' : 'part', index: pick.index } : { kind: 'project' })
const TURNS: Record<string, [number, number]> = { ArrowLeft: [-0.14, 0], ArrowRight: [0.14, 0], ArrowUp: [0, 0.1], ArrowDown: [0, -0.1] }

export default function MapView() {
  const graph = useWorkspace((s) => s.graph)!
  const layout = useWorkspace((s) => s.layout)
  const layoutFailed = useWorkspace((s) => s.layoutFailed)
  const target = useWorkspace((s) => s.target)
  const script = useRun((s) => s.script)
  const box = useRef<HTMLDivElement>(null)
  const scene = useRef<MapScene | null>(null)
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
        onSelect: (pick) => look(targetOf(pick)),
        onOpen: (pick) => pick && made.lookAt(functionsIn(graph, targetOf(pick))),
        onFrame: () => {
          const { player } = useRun.getState()
          return { signals: player ? player.at(clock.time) : null, busy: clock.playing }
        },
      })
    } catch {
      setFailed(true) // no WebGL here
      return
    }
    scene.current = made
    const unsubscribe = clock.subscribe(made.wake)
    return () => {
      unsubscribe()
      scene.current = null
      made.dispose()
    }
  }, [graph, layout])

  useEffect(() => {
    if (scene.current) scene.current.reducedMotion = reduced
  }, [reduced, layout])

  useEffect(() => {
    scene.current?.setFocus(sceneFocus(graph, target, script))
  }, [graph, layout, target, script])

  // The view moves when something else is looked at, not when a run starts or grows.
  useEffect(() => {
    if (target.kind === 'function') {
      const file = functionsIn(graph, parentOf(graph, target))
      scene.current?.lookAt(file, { around: target.index })
    } else scene.current?.lookAt(target.kind === 'project' ? null : functionsIn(graph, target))
  }, [graph, layout, target])

  const onKeyDown = (event: React.KeyboardEvent) => {
    const turn = TURNS[event.key]
    if (!turn) return
    scene.current?.turn(...turn)
    event.preventDefault()
  }
  const zoom = (factor: number) => () => scene.current?.zoom(factor)
  useKeys({ '+': zoom(0.82), '=': zoom(0.82), '-': zoom(1.22), '0': () => scene.current?.lookAt(null, { reset: true }) })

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
      <div className="stage-tools">
        <IconButton icon="plus" name="Zoom in" keys="+" onClick={() => scene.current?.zoom(0.75)} />
        <IconButton icon="minus" name="Zoom out" keys="-" onClick={() => scene.current?.zoom(1.33)} />
        <IconButton icon="fit" name="Show everything" keys="0" onClick={() => scene.current?.lookAt(null, { reset: true })} />
      </div>
    </div>
  )
}
