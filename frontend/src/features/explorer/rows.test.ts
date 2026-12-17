import { expect, it } from 'vitest'
import { buildGraph } from '../../model/graph'
import { madeUpProject } from '../../shared/test/project'
import { keyOf, treeRows } from './rows'

it('keeps the same part open when another one is hidden', () => {
  const before = buildGraph(madeUpProject([2, 2, 2]))
  const open = new Set([keyOf(before, { kind: 'part', index: 2 })])
  const after = { ...before, parts: before.parts.slice(1), filesOfPart: before.filesOfPart.slice(1) }
  const openPart = (graph: typeof before) => treeRows(graph, open).filter((row) => row.open).map((row) => row.name)
  expect(openPart(before)).toEqual([before.parts[2].name])
  expect(openPart(after)).toEqual(openPart(before))
})
