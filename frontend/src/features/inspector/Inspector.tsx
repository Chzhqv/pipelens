/** Everything known about what is looked at, with the code next to it. */
import type { CSSProperties } from 'react'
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
  return (
    <aside className="inspector" aria-label="Details" style={tint}>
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
