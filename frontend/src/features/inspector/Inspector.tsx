/** Everything known about what is looked at, with the code next to it. */
import { type CSSProperties, useLayoutEffect, useRef } from 'react'
import { pathTo, targetName } from '../../model/target'
import { useWorkspace } from '../../model/workspace'
import { cssColor, partTint } from '../../shared/palette'
import { FunctionDetails } from './FunctionDetails'
import { FileDetails } from './FileDetails'
import { LinkDetails } from './LinkDetails'
import { PartDetails } from './PartDetails'
import { ProjectDetails } from './ProjectDetails'
import './inspector.css'

export function Inspector() {
  const graph = useWorkspace((s) => s.graph)!
  const target = useWorkspace((s) => s.target)
  const look = useWorkspace((s) => s.look)
  const path = pathTo(graph, target)
  const part = path[0]?.kind === 'part' ? path[0].index : -1
  const tint = { '--tint': cssColor(partTint(part, graph.parts[part]?.kind ?? '')) } as CSSProperties

  // Another page starts at its top. When the button that led here is gone with the old page, the focus stays in the panel.
  const box = useRef<HTMLElement>(null)
  const focused = useRef(false)
  const page = target.kind === 'project' ? 'project' : `${target.kind}${target.index}`
  useLayoutEffect(() => {
    box.current!.scrollTop = 0
    if (focused.current && !box.current!.contains(document.activeElement)) box.current!.focus()
  }, [page])
  return (
    <aside className="inspector" aria-label="Details" style={tint} ref={box} tabIndex={-1} onFocus={() => (focused.current = true)} onBlur={() => (focused.current = false)}>
      {path.length > 1 && (
        <p className="inspector-path">
          {path.slice(0, -1).map((step, i) => (
            <button key={i} type="button" onClick={() => look(step)}>{targetName(graph, step)}</button>
          ))}
        </p>
      )}
      {target.kind === 'project' && <ProjectDetails graph={graph} />}
      {target.kind === 'part' && <PartDetails key={target.index} graph={graph} index={target.index} />}
      {target.kind === 'file' && <FileDetails key={target.index} graph={graph} index={target.index} />}
      {target.kind === 'function' && <FunctionDetails key={target.index} graph={graph} index={target.index} />}
      {target.kind === 'link' && <LinkDetails key={target.index} graph={graph} index={target.index} />}
    </aside>
  )
}
