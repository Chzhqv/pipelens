/** What most code of a part or a file goes through, and what those functions call: the content of a list window. */
import { namesOf } from './callSite'
import { type Graph, linksOf, mostLinked } from './graph'
import { functionsIn, type Target } from './target'

export interface Hub {
  node: number
  /** The functions it calls, the most linked first. */
  calls: number[]
}

export function hubsOf(graph: Graph, target: Target, most: number): Hub[] {
  return mostLinked(graph, functionsIn(graph, target)).slice(0, most).map((node) => ({
    node,
    calls: mostLinked(graph, Array.from(linksOf(graph.outgoing, node), (link) => graph.links.to[link]).filter((to) => to !== node)),
  }))
}

/** A function as one calls it: a constructor by its class. */
export const calledName = (graph: Graph, f: number) => namesOf(graph.functions[f].name)[0]

export const LIST_ROWS = 3
/** The size of a list window, so that the diagram can keep room for it. windows.css says the same. */
export const LIST_WIDTH = 212
export const listHeight = (hubs: Hub[]) => hubs.reduce((sum, hub) => sum + (hub.calls.length > 0 ? 34 : 20), 36)
