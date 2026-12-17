import { expect, it } from 'vitest'
import { madeUpProject } from '../shared/test/project'
import { buildGraph, findLink, linksOf, reach } from './graph'
import { findTarget, nameTarget } from './names'
import { callersFirst } from './order'
import { findByName } from './search'
import { focusOn, parentOf, pathTo, PROJECT } from './target'

const raw = madeUpProject([40, 12, 3])
raw.calls.caller.push(0, 0)
raw.calls.callee.push(5, 5)
raw.calls.line.push(4, 6)
raw.calls.confidence.push(1, 0)
const graph = buildGraph(raw)

it('joins repeated calls into one link, as sure as the surest of them', () => {
  const link = findLink(graph, 0, 5)
  expect(graph.links.calls[link]).toBe(2)
  expect(graph.links.confidence[link]).toBe(0)
  expect(graph.links.count).toBeLessThan(raw.calls.caller.length)
})

it('lists every link once on each side', () => {
  const out = graph.functions.flatMap((_, f) => [...linksOf(graph.outgoing, f)])
  const back = graph.functions.flatMap((_, f) => [...linksOf(graph.incoming, f)])
  expect(out.sort((a, b) => a - b)).toEqual([...Array(graph.links.count).keys()])
  expect(back.sort((a, b) => a - b)).toEqual([...Array(graph.links.count).keys()])
})

it('reaches everything along the chain of calls', () => expect(reach(graph, 0)).toBe(graph.functions.length))

it('names a target and finds it again, also after a new import', () => {
  for (const target of [{ kind: 'part', index: 1 }, { kind: 'file', index: 2 }, { kind: 'function', index: 41 }] as const) {
    expect(findTarget(buildGraph(madeUpProject([40, 12, 3])), nameTarget(graph, target))).toEqual(target)
  }
  expect(findTarget(graph, 'fn:gone')).toEqual(PROJECT)
})

it('goes up from a function to its file, its part and the project', () => {
  expect(pathTo(graph, { kind: 'function', index: 45 }).map((t) => t.kind)).toEqual(['part', 'file', 'function'])
  expect(parentOf(graph, { kind: 'part', index: 0 })).toEqual(PROJECT)
})

it('a chosen function is bright, its neighbours too, the rest steps back', () => {
  const { nodes, named } = focusOn(graph, { kind: 'function', index: 0 })
  expect(nodes[0]).toBe(1)
  expect(nodes[1]).toBeGreaterThan(0.9)
  expect(nodes.filter((seen) => seen < 0.2).length).toBeGreaterThan(40)
  expect(named[0]).toBe(0)
})

it('finds by name: exact names first, and all words must match', () => {
  expect(findByName(graph, 'f5', 5)[0]).toEqual({ kind: 'function', index: 5 })
  expect(findByName(graph, 'part1 file', 5).every((t) => t.kind === 'file')).toBe(true)
  expect(findByName(graph, 'nothing like it', 5)).toEqual([])
})

it('orders callers first, also when two call each other', () => {
  // 0 is called by nobody, 3 calls nobody; 1 calls 2 often, 2 calls 1 once.
  const calls = [[0, 1, 0, 0], [0, 0, 9, 2], [0, 1, 0, 4], [0, 0, 0, 0]]
  expect(callersFirst([3, 2, 1, 0], calls)).toEqual([0, 1, 2, 3])
})
