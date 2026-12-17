import { describe, expect, it } from 'vitest'
import type { RecordedEvent, Tour } from '../shared/api/types.gen'
import { madeUpProject } from '../shared/test/project'
import { callsWritten, namesOf, placeOfCall } from './callSite'
import { follow, framesOfRun, trailTo } from './chain'
import { buildGraph } from './graph'
import { scriptOfEvents, scriptOfTour } from './script'

/** Functions a, b, c, d. a calls b on lines 3 and 7, and c on line 5; b calls d on line 12. */
function project() {
  const raw = madeUpProject([4])
  raw.calls = { caller: [0, 0, 0, 1], callee: [1, 2, 1, 3], line: [3, 5, 7, 12], confidence: [0, 0, 1, 0] }
  return buildGraph(raw)
}
const graph = project()
const id = (f: number) => graph.functions[f].id

describe('where a call is written', () => {
  it('finds the called name, not a longer name around it', () => {
    expect(placeOfCall(['  const opened = reopen(x) || open(x)'], 10, 10, 'Store.open')).toEqual({ line: 10, from: 30, to: 34 })
  })
  it('prefers the name that is called over one that is only mentioned', () => {
    expect(placeOfCall(['send = client.send(send_later)'], 1, 1, 'Client.send')).toEqual({ line: 1, from: 14, to: 18 })
  })
  it('goes on to the next lines of a long call, but not for a mere mention', () => {
    expect(placeOfCall(['await client', '  .messages', '  .create({'], 5, 5, 'Messages.create')).toEqual({ line: 7, from: 3, to: 9 })
    expect(placeOfCall(['handlers[kind](text)', 'log = open'], 5, 5, 'open')).toBeNull()
  })
  it('knows that a constructor is called by its class, and private and generic names', () => {
    expect(namesOf('board.BoardError.constructor')[0]).toBe('BoardError')
    expect(placeOfCall(['throw new BoardError("no")'], 1, 1, 'BoardError.constructor')).toEqual({ line: 1, from: 10, to: 20 })
    expect(placeOfCall(['super().__init__(x)'], 1, 1, 'Base.__init__')).toEqual({ line: 1, from: 8, to: 16 })
    expect(placeOfCall(['this.#dispatch(x)'], 1, 1, 'Handler.#dispatch')).toEqual({ line: 1, from: 5, to: 14 })
    expect(placeOfCall(['let x = parse::<u8>(s)'], 1, 1, 'parse')?.from).toBe(8)
  })
  it('lists every call of a function in the order of the code, also two to the same function', () => {
    expect(callsWritten(graph, 0).map((c) => [c.to, c.line, c.sure])).toEqual([[1, 3, true], [2, 5, true], [1, 7, false]])
  })
})

describe('the chain of a run', () => {
  const event = (n: number, kind: string, f: number, depth: number) => ({ n, kind, function: id(f), name: '', file: '', line: 1, t_us: n * 100, depth, thread: 0 })
  const script = scriptOfEvents(graph, [
    event(1, 'call', 0, 0), event(2, 'call', 1, 1), event(3, 'call', 3, 2), event(4, 'return', 3, 2), event(5, 'return', 1, 1),
    event(6, 'call', 2, 1), event(7, 'return', 2, 1), event(8, 'call', 1, 1), event(9, 'return', 1, 1), event(10, 'return', 0, 0),
  ] as RecordedEvent[])
  const at = (step: number) => framesOfRun(graph, script, step).map((f) => [f.node, f.call && [f.call.to, f.call.line, f.call.state]])

  it('shows the open calls, each with the line that leads on, and where the run goes next', () => {
    expect(at(-1)).toEqual([])
    expect(at(0)).toEqual([[0, [1, 3, 'next']]])
    expect(at(1)).toEqual([[0, [1, 3, 'now']], [1, [3, 12, 'next']]])
    expect(at(2)).toEqual([[0, [1, 3, 'now']], [1, [3, 12, 'now']], [3, null]])
  })
  it('keeps the call that has just returned until the next one', () => {
    expect(at(3)).toEqual([[0, [1, 3, 'now']], [1, [3, 12, 'done']]])
    expect(at(4)).toEqual([[0, [2, 5, 'next']]])
    expect(at(9)).toEqual([])
  })
  it('takes the later place for the second call of the same function, and says there are two', () => {
    expect(framesOfRun(graph, script, 7)[0].call).toEqual({ to: 1, line: 7, places: 2, state: 'now' })
  })
  it('keeps only the innermost calls when there are many', () => {
    expect(framesOfRun(graph, script, 2, 2).map((f) => f.node)).toEqual([1, 3])
  })
  it('takes the line from a trace, which knows it', () => {
    const stop = (kind: string, f: number, line: number, depth: number) => ({ kind, function: id(f), line, depth, confidence: 'exact' })
    const trace = scriptOfTour(graph, { stops: [stop('enter', 0, 1, 0), stop('enter', 1, 7, 1)] } as unknown as Tour)
    expect(framesOfRun(graph, trace, 1)[0].call).toEqual({ to: 1, line: 7, places: 1, state: 'now' })
  })
})

describe('the way a person went', () => {
  const nodes = (frames: { node: number }[]) => frames.map((f) => f.node)
  it('goes on through calls, back to where they were, and starts anew elsewhere', () => {
    const one = trailTo(graph, [], 0)
    const two = trailTo(graph, one, 1)
    expect(two[0].call).toMatchObject({ to: 1, line: 3 })
    const three = trailTo(graph, two, 3)
    expect(nodes(three)).toEqual([0, 1, 3])
    expect(nodes(trailTo(graph, three, 1))).toEqual([0, 1])
    expect(trailTo(graph, three, 1).at(-1)!.call).toBeNull()
    expect(nodes(trailTo(graph, three, 2))).toEqual([2])
  })
  it('remembers which of two calls was clicked', () => {
    const way = follow(trailTo(graph, [], 0), 0, 1, 7)
    expect(way[0].call?.line).toBe(7)
    expect(trailTo(graph, way, 1)).toBe(way)
  })
})
