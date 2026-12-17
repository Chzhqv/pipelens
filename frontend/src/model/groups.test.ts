import { expect, it } from 'vitest'
import { madeUpProject } from '../shared/test/project'
import { buildGraph } from './graph'

/** A project with one part; `files`: path and the names of its functions. */
function project(files: Record<string, string[]>) {
  const raw = madeUpProject([1])
  const made = raw.functions[0]
  raw.files = Object.keys(files).map((path) => ({ path, part: 0, language: 'python' }))
  raw.functions = Object.values(files).flatMap((names, file) => names.map((name, i) => ({ ...made, id: `fn:${file}:${name}`, name, file, line: i * 10 + 1 })))
  raw.calls = { caller: [], callee: [], line: [], confidence: [] }
  return buildGraph(raw)
}
const many = (count: number, prefix = 'f') => Array.from({ length: count }, (_, i) => `${prefix}${i}`)
const named = (files: Record<string, string[]>) => project(files).groups.list.map((g) => `${g.name} ${g.functions.length}`)

it('names the groups of a part after its files, the largest first', () => {
  const graph = project({ 'app/cli/board.ts': many(5), 'app/cli/monitor.ts': many(8), 'app/cli/setup.ts': many(4) })
  expect(graph.groups.list.map((g) => [g.name, g.file])).toEqual([['monitor', 1], ['board', 0], ['setup', 2]])
  expect([...graph.groups.of]).toEqual([...many(5).fill('1'), ...many(8).fill('0'), ...many(4).fill('2')].map(Number))
})

it('puts files with a function or two together', () => {
  expect(named({ 'a/x.py': many(9), 'a/y.py': many(6), 'a/p.py': ['p'], 'a/q.py': ['q', 'r'] })).toEqual(['x 9', 'y 6', 'other 3'])
})

it('splits a large file by its classes, and leaves small classes with the file', () => {
  expect(named({ 'a/board.ts': [...many(20, 'Board.m'), ...many(9, 'Store.m'), ...many(4), 'Oops.constructor'], 'a/hub.ts': many(5) })).toEqual(['Board 20', 'Store 9', 'board 5', 'hub 5'])
})

it('goes into the folder that holds most, also when there are many others', () => {
  const files: Record<string, string[]> = { 'a/lang/rust/link.py': many(40), 'a/lang/rust/parse.py': many(20), 'a/lang/python/parse.py': many(30) }
  for (let i = 0; i < 12; i++) files[`a/m${String(i).padStart(2, '0')}.py`] = many(4)
  const names = named(files)
  expect(names.slice(0, 3)).toEqual(['link 40', 'python 30', 'parse 20'])
  expect(names.length).toBeLessThanOrEqual(14)
  expect(new Set(names.map((name) => name.split(' ')[0])).size).toBe(names.length)
})

it('gives no name to what cannot be divided', () => {
  expect(named({ 'a/x.py': many(30) })).toEqual([])
  expect(named({ 'a/x.py': many(2), 'a/y.py': many(2) })).toEqual([])
})
