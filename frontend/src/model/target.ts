/** What a person can look at: the project, a part, a file, a function, or the link between two parts. Also what is bright on the map for it. */
import { functionsOfPart, type Graph, linksOf } from './graph'

export type Target = { kind: 'project' } | { kind: 'part' | 'file' | 'function' | 'link'; index: number }
export const PROJECT: Target = { kind: 'project' }

export const sameTarget = (a: Target, b: Target) => a.kind === b.kind && (a.kind === 'project' || a.index === (b as { index: number }).index)

/** One level up: function → file → part → project. */
export function parentOf(graph: Graph, target: Target): Target {
  if (target.kind === 'function') return { kind: 'file', index: graph.functions[target.index].file }
  if (target.kind === 'file' && graph.files[target.index].part >= 0) return { kind: 'part', index: graph.files[target.index].part }
  return PROJECT
}

/** From the project down to the target, the project itself left out. */
export function pathTo(graph: Graph, target: Target): Target[] {
  const path: Target[] = []
  for (let at = target; at.kind !== 'project'; at = parentOf(graph, at)) path.unshift(at)
  return path
}

const partName = (graph: Graph, key: string) => graph.parts[graph.partByKey.get(key) ?? -1]?.name ?? key

export const linkName = (graph: Graph, link: number) =>
  `${partName(graph, graph.partLinks[link].source)} → ${partName(graph, graph.partLinks[link].target)}`

/** The links of the map that go from one part to the other. */
export function linksBetween(graph: Graph, partLink: number): number[] {
  const { source, target } = graph.partLinks[partLink]
  const [a, b] = [graph.partByKey.get(source), graph.partByKey.get(target)]
  const found: number[] = []
  for (let i = 0; i < graph.links.count; i++) {
    if (graph.partOf[graph.links.from[i]] === a && graph.partOf[graph.links.to[i]] === b) found.push(i)
  }
  return found
}

export function targetName(graph: Graph, target: Target): string {
  if (target.kind === 'project') return graph.project
  if (target.kind === 'part') return graph.parts[target.index].name
  if (target.kind === 'file') return graph.files[target.index].path.split('/').at(-1)!
  if (target.kind === 'link') return linkName(graph, target.index)
  return graph.functions[target.index].name
}

/** The functions inside a target. */
export function functionsIn(graph: Graph, target: Target): number[] {
  if (target.kind === 'part') return functionsOfPart(graph, target.index)
  if (target.kind === 'file') return graph.functionsOfFile[target.index]
  if (target.kind === 'function') return [target.index]
  if (target.kind === 'link') {
    return [...new Set(linksBetween(graph, target.index).flatMap((i) => [graph.links.from[i], graph.links.to[i]]))]
  }
  return graph.functions.map((_, i) => i)
}

/** How visible each function and link is, 0 to 1. */
export interface Focus {
  nodes: Float32Array
  links: Float32Array
  /** Functions whose names are worth showing, the most linked first. */
  named: number[]
}

const DIM_NODE = 0.1
const NEAR_NODE = 0.72
const REST_LINK = 0.2
const DIM_LINK = 0.012

export function focusOn(graph: Graph, target: Target): Focus {
  const nodes = new Float32Array(graph.functions.length)
  const links = new Float32Array(graph.links.count)
  const byDegree = (a: number, b: number) => graph.degree[b] - graph.degree[a] || a - b
  if (target.kind === 'project') {
    graph.partOf.forEach((part, f) => {
      nodes[f] = part < 0 ? 0 : graph.parts[part].kind === 'code' ? 0.92 : 0.45
    })
    return { nodes, links: links.fill(REST_LINK), named: [] }
  }
  nodes.fill(DIM_NODE)
  links.fill(DIM_LINK)
  const inside = functionsIn(graph, target)
  if (target.kind === 'link') {
    for (const link of linksBetween(graph, target.index)) links[link] = 0.75
    for (const f of inside) nodes[f] = 1
    return { nodes, links, named: inside.sort(byDegree).slice(0, 18) }
  }
  const isInside = new Uint8Array(graph.functions.length)
  for (const f of inside) isInside[f] = 1
  const near = new Set<number>()
  const single = target.kind === 'function'
  for (const f of inside) {
    for (const side of [graph.outgoing, graph.incoming]) {
      for (const link of linksOf(side, f)) {
        const other = graph.links.from[link] === f ? graph.links.to[link] : graph.links.from[link]
        links[link] = single ? 0.9 : isInside[other] ? 0.5 : 0.26
        if (!isInside[other]) near.add(other)
      }
    }
  }
  for (const f of near) nodes[f] = single ? 0.95 : NEAR_NODE * 0.6
  for (const f of inside) nodes[f] = 1
  const named = single ? [...inside, ...[...near].sort(byDegree).slice(0, 28)] : [...inside].sort(byDegree).slice(0, 22)
  return { nodes, links, named }
}

/** While a run is shown and nothing else is looked at: what takes part is visible, the rest steps back. */
export function focusOnRun(graph: Graph, steps: Array<{ node: number; link: number }>): Focus {
  const nodes = new Float32Array(graph.functions.length).fill(DIM_NODE)
  const links = new Float32Array(graph.links.count).fill(DIM_LINK)
  for (const step of steps) {
    nodes[step.node] = 0.6
    if (step.link >= 0) links[step.link] = 0.3
  }
  return { nodes, links, named: [] }
}
