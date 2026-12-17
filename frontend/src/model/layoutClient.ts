/** Asks the worker for a project's layout. */
import type { Graph } from './graph'
import { computeLayout, type Layout, type LayoutInput } from './layout'

export const layoutInput = (graph: Graph): LayoutInput => ({
  groups: graph.groups.list.length,
  groupOf: graph.groups.of,
  parts: graph.parts.length,
  partOf: graph.partOf,
  from: graph.links.from,
  to: graph.links.to,
  degree: graph.degree,
})

export function layoutOf(graph: Graph): Promise<Layout> {
  const input = layoutInput(graph)
  if (typeof Worker === 'undefined') return Promise.resolve(computeLayout(input)) // tests
  return new Promise((resolve, reject) => {
    const worker = new Worker(new URL('./layout.worker.ts', import.meta.url), { type: 'module' })
    worker.onmessage = (event: MessageEvent<Layout>) => {
      resolve(event.data)
      worker.terminate()
    }
    worker.onerror = (event) => {
      reject(new Error(event.message || 'The layout could not be worked out.'))
      worker.terminate()
    }
    worker.postMessage(input)
  })
}
