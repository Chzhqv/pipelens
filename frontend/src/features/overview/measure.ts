/** Numbers for the overview, worked out from the graph. */
import type { Graph } from '../../model/graph'
import { callersFirst } from '../../model/order'

/** The code parts, callers first. */
export const orderParts = (graph: Graph): number[] =>
  callersFirst(graph.parts.map((_, i) => i).filter((i) => graph.parts[i].kind === 'code'), callsBetween(graph))

/** calls[a][b]: calls from part a to part b, as counted for the part links. */
export function callsBetween(graph: Graph): number[][] {
  const calls = graph.parts.map(() => graph.parts.map(() => 0))
  for (const link of graph.partLinks) {
    const [a, b] = [graph.partByKey.get(link.source), graph.partByKey.get(link.target)]
    if (a !== undefined && b !== undefined) calls[a][b] = link.calls
  }
  return calls
}

/** Code parts by their number of functions, the largest first. */
export const partsBySize = (graph: Graph) =>
  graph.parts.map((_, i) => i).filter((i) => graph.parts[i].kind === 'code').sort((a, b) => graph.parts[b].counts.functions - graph.parts[a].counts.functions)

/** The functions of the product's own code with the highest value. */
export function topFunctions(graph: Graph, value: (f: number) => number, count: number): number[] {
  return graph.functions
    .map((_, f) => f)
    .filter((f) => graph.parts[graph.partOf[f]]?.kind === 'code' && graph.functions[f].kind !== 'module')
    .sort((a, b) => value(b) - value(a))
    .slice(0, count)
}

export const lengthOf = (graph: Graph, f: number) => graph.functions[f].end_line - graph.functions[f].line + 1
