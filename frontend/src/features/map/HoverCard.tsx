/** What the pointer is on, in the corner of the map: it never covers what is being looked at. */
import type { Pick } from '../../engine/types'
import type { Graph } from '../../model/graph'
import { plural } from '../../shared/format'
import { cssColor, partTint } from '../../shared/palette'

export function HoverCard({ graph, pick }: { graph: Graph; pick: NonNullable<Pick> }) {
  const index = pick.kind === 'ball' ? pick.index : graph.partOf[pick.index]
  const part = graph.parts[index]
  const tint = { '--tint': cssColor(partTint(index, part?.kind ?? '')) } as React.CSSProperties
  if (pick.kind === 'ball') {
    return (
      <div className="map-card" style={tint}>
        <strong><i className="dot" />{part.name}</strong>
        <span>{plural(part.counts.files, 'file')}, {plural(part.counts.functions, 'function')}</span>
      </div>
    )
  }
  const f = graph.functions[pick.index]
  const calls = graph.outgoing.start[pick.index + 1] - graph.outgoing.start[pick.index]
  return (
    <div className="map-card" style={tint}>
      <strong className="is-code"><i className="dot" />{f.name}</strong>
      <span>{graph.files[f.file].path}:{f.line}</span>
      <span>calls {calls}, called by {graph.degree[pick.index] - calls}</span>
    </div>
  )
}
