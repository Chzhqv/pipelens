/** From the project's words to the engine's: balls, tints, names, and what is bright. */
import type { SceneData, SceneFocus } from '../../engine/types'
import { type Graph, shortName } from '../../model/graph'
import type { Layout } from '../../model/layout'
import type { RunScript } from '../../model/script'
import type { StagePlan } from '../../model/stage'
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
    groups: graph.groups.list.map((group, i) => ({
      ball: group.part, x: layout.groups[i * 4], y: layout.groups[i * 4 + 1], z: layout.groups[i * 4 + 2], radius: layout.groups[i * 4 + 3],
      label: group.name, detail: plural(group.functions.length, 'function'),
    })),
    from: graph.links.from,
    to: graph.links.to,
    nameOf: (node) => shortName(graph.functions[node].name),
  }
}

/** What the windows over the map need to know: each ball is a part. */
export const stagePlan = (graph: Graph): StagePlan => ({
  boxes: graph.parts.map((part, index) => ({ target: { kind: 'part', index }, quiet: part.kind !== 'code' })),
  boxOf: graph.partOf,
})

const FAR = 0.22
const QUIET = 0.45

/** `script`: the run, when the stage follows it. */
export function sceneFocus(graph: Graph, target: Target, script: RunScript | null): SceneFocus {
  const onRun = script !== null
  const focus = onRun ? focusOnRun(graph, script.steps) : focusOn(graph, target)
  const balls = Float32Array.from(graph.parts, (part) => (target.kind !== 'project' || onRun ? FAR : part.kind === 'code' ? 1 : QUIET))
  if (onRun) {
    for (const step of script.steps) balls[graph.partOf[step.node]] = 0.9
    return { ...focus, selected: target.kind === 'function' ? target.index : -1, balls }
  }
  let part: Target = target
  while (part.kind === 'function' || part.kind === 'file') part = parentOf(graph, part)
  if (part.kind === 'part') balls[part.index] = 0.9
  if (part.kind === 'link') {
    const { source, target: end } = graph.partLinks[part.index]
    for (const key of [source, end]) balls[graph.partByKey.get(key)!] = 0.75
  }
  return { ...focus, selected: target.kind === 'function' ? target.index : -1, balls }
}
