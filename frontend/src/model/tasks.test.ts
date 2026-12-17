import { expect, it } from 'vitest'
import type { TourStart } from '../shared/api/types.gen'
import { madeUpProject } from '../shared/test/project'
import { buildGraph } from './graph'
import { choicesOf, filterChoices, titleOf } from './tasks'

const graph = buildGraph(madeUpProject([12, 4]))
const id = (f: number) => graph.functions[f].id
const task = (label: string, chooser: number, ...calls: number[]) => ({ id: `t ${label}`, label, function: id(chooser), line: 5, calls: calls.map(id) })
const start = (f: number, more: Partial<TourStart> = {}): TourStart => ({ function: id(f), node_id: '', label: `f${f}`, reasons: [], ...more })
const ways = (chooser: number, count: number) => Array.from({ length: count }, (_, i) => task(`way${i}`, chooser, 3))

const starts = [
  start(0, { reasons: ['main() function'], tasks: [task('post', 1, 4, 5), task('board-new', 1, 6)] }),
  start(7, { reasons: ['web route GET /imports'], route: 'GET /imports' }),
  start(8, { reasons: ['web route'], route: null }),
  start(1, { tasks: ways(1, 7) }),
  start(2, { tasks: ways(2, 9) }),
  start(3, { tasks: ways(3, 3) }),
]

it('lists each entry point with its tasks, the web routes, and functions that choose between many ways', () => {
  const groups = choicesOf(graph, starts, null)
  expect(groups.map((g) => [g.name, g.count])).toEqual([['f0', '2 tasks'], ['f8', ''], ['Web routes', '1 route'], ['f2', '9 tasks']])
  expect(groups[0].items[0]).toMatchObject({ name: 'post', detail: 'f4, f5' })
  expect(groups[2].items[0]).toMatchObject({ start: id(7), task: null, name: 'GET /imports', detail: 'f7' })
})

it('offers the tasks of one choice once, below the entry point that leads through most of the code', () => {
  const tasks = [task('post', 1, 4, 5)]
  const twice = [start(5, { reasons: ['public function'], tasks }), start(0, { reasons: ['public function'], tasks })]
  const groups = choicesOf(graph, twice, null)
  expect(groups).toHaveLength(2)
  expect(groups.map((g) => g.items.length)).toEqual([1, 0])
})

it('puts the chosen function first, also when an entry point offers the same tasks', () => {
  const groups = choicesOf(graph, starts, id(1))
  expect(groups[0]).toMatchObject({ name: 'f1', count: '7 tasks', whole: { detail: 'the chosen function' } })
})

it('finds a task by its name, by what it calls, and together with its entry point', () => {
  const groups = choicesOf(graph, starts, null)
  const found = (text: string) => filterChoices(groups, text).map((g) => `${g.name}: ${g.items.map((i) => i.name)}`)
  expect(found('post')).toEqual(['f0: post'])
  expect(found('f0 new')).toEqual(['f0: board-new'])
  expect(found('get imports')).toEqual(['Web routes: GET /imports'])
  expect(found('nothing like it')).toEqual([])
})

it('names a run after its entry point and its task', () => {
  const [first] = choicesOf(graph, starts, null)
  expect(titleOf(first.items[0], first.name)).toBe('f0 › post')
  expect(titleOf(first.whole!, first.name)).toBe('f0')
})
