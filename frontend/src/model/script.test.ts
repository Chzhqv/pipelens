import { describe, expect, it } from 'vitest'
import type { RecordedEvent, Tour } from '../shared/api/types.gen'
import { madeUpProject } from '../shared/test/project'
import { buildGraph, findLink } from './graph'
import { missedCalls, schedule, scriptOfEvents, scriptOfTour, stepsOfEvents } from './script'
import { SignalPlayer } from './signals'

const graph = buildGraph(madeUpProject([6]))
const id = (f: number) => graph.functions[f].id
let n = 0
const event = (kind: RecordedEvent['kind'], f: number | null, t_us: number, depth: number, more: Partial<RecordedEvent> = {}): RecordedEvent => ({
  n: ++n, kind, name: 'f', file: 'part0/file0.py', line: 1, t_us, depth, thread: 0, function: f === null ? null : id(f), ...more,
})

describe('a recording as a script', () => {
  it('pairs calls with their ends and keeps who called whom', () => {
    const script = scriptOfEvents(graph, [event('call', 0, 0, 0), event('call', 1, 100, 1), event('return', 1, 400, 1), event('return', 0, 900, 0)])
    expect(script.steps.map((s) => [s.kind, s.node, s.from, s.depth])).toEqual([['call', 0, -1, 0], ['call', 1, 0, 1], ['return', 1, 0, 1], ['return', 0, -1, 0]])
    expect(script.spans.map((s) => [s.node, s.us])).toEqual([[0, 900], [1, 300]])
    expect(script.steps[1].link).toBeGreaterThanOrEqual(0) // f0 calls f1 in the made-up project
  })

  it('leaves out functions the map does not know, and links what they call to the caller above', () => {
    const steps = stepsOfEvents(graph, [event('call', 0, 0, 0), event('call', null, 1, 1), event('call', 2, 2, 2), event('return', 2, 3, 2), event('return', null, 4, 1)])
    expect(steps.map((s) => [s.kind, s.node, s.from, s.depth])).toEqual([['call', 0, -1, 0], ['call', 2, 0, 1], ['return', 2, 0, 1]])
  })

  it('keeps the stacks of two threads apart', () => {
    const steps = stepsOfEvents(graph, [event('call', 0, 0, 0), event('call', 3, 1, 0, { thread: 1 }), event('call', 1, 2, 1), event('call', 4, 3, 1, { thread: 1 })])
    expect(steps.map((s) => [s.node, s.from])).toEqual([[0, -1], [3, -1], [1, 0], [4, 3]])
  })

  it('marks a call that ended with an error, by its type', () => {
    const script = scriptOfEvents(graph, [event('call', 0, 0, 0), event('error', 0, 10, 0, { error: 'ValueError' })])
    expect(script.spans[0].failed).toBe(true)
    expect(script.steps[1].note).toBe('ValueError')
  })

  it('keeps the order of time and never makes a long run longer than it can be watched', () => {
    const events = Array.from({ length: 8000 }, (_, i) => event(i % 2 ? 'return' : 'call', i % 5, i * 1000, 0))
    const script = scriptOfEvents(graph, events)
    expect(script.duration).toBeLessThan(77_000)
    expect(script.steps.every((s, i) => i === 0 || s.at >= script.steps[i - 1].at)).toBe(true)
  })

  it('finds the calls that happened and have no line on the map, each once with its count', () => {
    const to = graph.functions.findIndex((_, f) => f > 0 && findLink(graph, 0, f) < 0)
    const once = [event('call', to, 1, 1), event('return', to, 2, 1)]
    const script = scriptOfEvents(graph, [event('call', 0, 0, 0), event('call', 1, 1, 1), event('return', 1, 1, 1), ...once, ...once, event('return', 0, 9, 0)])
    expect(missedCalls(script)).toEqual([{ from: 0, to, count: 2, step: 3 }])
    expect(missedCalls({ ...script, source: 'trace' })).toEqual([])
  })

  it('closes calls that never ended when the run was stopped', () => {
    const script = scriptOfEvents(graph, [event('call', 0, 0, 0), event('call', 1, 5, 1)])
    expect(script.spans.every((s) => s.end > s.start)).toBe(true)
  })
})

it('a trace becomes the same kind of script', () => {
  const stop = (kind: 'enter' | 'return', f: number, depth: number) => ({ n: 1, kind, function: id(f), node_id: '', from_node_id: null, edge_id: null, backwards: false, file: '', line: 3, depth, confidence: 'exact', option: null, seen_before: null }) as unknown as Tour['stops'][number]
  const tour = { import_id: 'imp', start: id(0), source: 'static', cut: null, stops: [stop('enter', 0, 0), stop('enter', 1, 1), stop('return', 0, 0), stop('enter', 3, 1)] } as Tour
  const script = scriptOfTour(graph, tour)
  expect(script.steps.map((s) => [s.kind, s.node, s.from])).toEqual([['call', 0, -1], ['call', 1, 0], ['return', 1, 0], ['call', 3, 0]])
  expect(script.source).toBe('trace')
})

describe('signals', () => {
  const script = scriptOfEvents(graph, [event('call', 0, 0, 0), event('call', 1, 50_000, 1), event('return', 1, 90_000, 1), event('return', 0, 120_000, 0)])
  const player = () => new SignalPlayer(script, graph.functions.length, graph.links.count)
  const [first, second, back] = script.steps

  it('a pulse leaves after its caller has fired and arrives when the function fires', () => {
    expect(second.leaves).toBeGreaterThanOrEqual(first.at)
    expect(player().at(second.at - 1).pulses[0]).toMatchObject({ from: 0, to: 1, kind: 'call' })
    expect(player().at(second.at - 1).pulses[0].along).toBeGreaterThan(0.95)
    expect(player().at(second.at).energy[1]).toBeCloseTo(1)
  })

  it('a function fires, stays half lit while it runs, and keeps a faint glow after it', () => {
    const p = player()
    const held = p.at(back.at - 1).energy[0]
    const after = p.at(script.duration + 5000).energy[0]
    expect(held).toBeGreaterThan(0.4)
    expect(after).toBeGreaterThan(0.05)
    expect(after).toBeLessThan(0.2)
    expect(p.at(script.duration + 5000).energy[3]).toBe(0)
  })

  it('shows the same at a moment whether it was played to or jumped to', () => {
    const played = player()
    for (let t = 0; t < back.at; t += 16) played.at(t)
    const jumped = player()
    jumped.at(script.duration)
    expect([...jumped.at(back.at).energy]).toEqual([...played.at(back.at).energy])
    expect(jumped.at(back.at).stack).toEqual(played.at(back.at).stack)
  })

  it('a live run that grows does not jump', () => {
    const p = player()
    const before = [...p.at(second.at + 10).energy]
    p.extend(schedule(script.steps.map((s) => ({ ...s })), 'recording', null))
    expect([...p.at(second.at + 10).energy]).toEqual(before)
  })
})
