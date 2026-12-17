/** From the project's words to the engine's: balls, tints, names, and what is bright. */
import type { SceneData, SceneFocus } from '../../engine/types'
import { type Graph, shortName } from '../../model/graph'
import type { Layout } from '../../model/layout'
import type { RunScript } from '../../model/script'
import { focusOn, focusOnRun, parentOf, type Target } from '../../model/target'
import { plural } from '../../shared/format'
import { partTint } from '../../shared/palette'

export function sceneData(graph: Graph, layout: Layout): SceneData {
  return {
    nodes: layout.nodes,
    sizes: layout.sizes,
    ballOf: graph.partOf,
    balls: graph.parts.map((part, i) => ({
      x: layout.parts[i * 4],
      y: layout.parts[i * 4 + 1],
      z: layout.parts[i * 4 + 2],
      radius: layout.parts[i * 4 + 3],
      tint: partTint(i, part.kind),
      label: part.name,
      detail: plural(part.counts.functions, 'function'),
      quiet: part.kind !== 'code',
    })),
    from: graph.links.from,
    to: graph.links.to,
    nameOf: (node) => shortName(graph.functions[node].name),
  }
}

export function sceneFocus(graph: Graph, target: Target, script: RunScript | null): SceneFocus {
  const focus = script && target.kind === 'project' ? focusOnRun(graph, script.steps) : focusOn(graph, target)
  let part: Target = target
  while (part.kind === 'function' || part.kind === 'file') part = parentOf(graph, part)
  return { ...focus, selected: target.kind === 'function' ? target.index : -1, ball: part.kind === 'part' ? part.index : -1 }
}
