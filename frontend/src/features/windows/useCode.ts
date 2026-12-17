import { useEffect, useState } from 'react'
import type { Graph } from '../../model/graph'
import { codeOf } from '../../model/source'

/** The lines of a function: at once when they are known, else when they have come. 'failed': they cannot be read. */
export function useCode(graph: Graph, node: number): string[] | null | 'failed' {
  const [came, setCame] = useState<{ node: number; lines: string[] | 'failed' } | null>(null)
  useEffect(() => {
    let wanted = true
    const asked = codeOf(graph, node)
    if (asked.lines) return
    asked.promise.then((lines) => wanted && setCame({ node, lines }), () => wanted && setCame({ node, lines: 'failed' }))
    return () => {
      wanted = false
    }
  }, [graph, node])
  if (came?.node === node) return came.lines
  return codeOf(graph, node).lines
}
