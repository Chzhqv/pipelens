import { describe, expect, it } from 'vitest'
import type { RunEvent } from '../../shared/api/types.gen'
import { numbered, qaRun } from '../test/fakeEvents'
import { emptyRun, runReducer } from './reducer'

const reduce = (events: RunEvent[], from = emptyRun) => events.reduce(runReducer, from)

describe('runReducer', () => {
  it('follows a successful run', () => {
    const view = reduce(qaRun())
    expect(view.status).toBe('succeeded')
    expect(view.outputs).toEqual({ answer: 'Blue light scatters.' })
    expect(view.nodes.llm1).toMatchObject({ status: 'done', text: 'Blue light scatters.', durationMs: 900, tokens: 12 })
    expect(Object.values(view.nodes).map((n) => n.status)).toEqual(['done', 'done', 'done', 'done'])
    expect(view.lastSeq).toBe(12)
  })

  it('shows a node as running while its tokens stream', () => {
    const view = reduce(qaRun().slice(0, 7))
    expect(view.status).toBe('running')
    expect(view.nodes.llm1).toMatchObject({ status: 'running', text: 'Blue light ' })
    expect(view.nodes.out).toBeUndefined()
  })

  it('handles skip, fail, log and cancel', () => {
    const view = reduce(
      numbered(
        { type: 'run_started', flow_id: 'f' },
        { type: 'node_started', node_id: 'a' },
        { type: 'node_log', node_id: 'a', message: 'retrying' },
        { type: 'node_failed', node_id: 'a', error: { kind: 'http', message: 'HTTP 500' } },
        { type: 'node_skipped', node_id: 'b', reason: 'upstream_failed' },
        { type: 'run_finished', status: 'failed', error: { kind: 'http', message: 'HTTP 500' } },
      ),
    )
    expect(view.nodes.a).toMatchObject({ status: 'failed', error: { message: 'HTTP 500' } })
    expect(view.nodes.b).toMatchObject({ status: 'skipped', skipReason: 'upstream_failed' })
    expect(view.log.map((l) => l.message)).toContain('retrying')
    expect(view.status).toBe('failed')
  })

  it('ignores duplicates and older events', () => {
    const events = qaRun()
    const view = reduce(events.slice(0, 8))
    expect(runReducer(view, events[7])).toBe(view) // same token again
    expect(runReducer(view, events[1])).toBe(view)
  })

  it('ignores an event that jumps ahead, then accepts it once the gap is filled', () => {
    const events = qaRun()
    const view = reduce(events.slice(0, 6))
    expect(runReducer(view, events[7])).toBe(view)
    expect(reduce(events.slice(6, 8), view).nodes.llm1.text).toBe('Blue light scatters.')
  })

  it('a replay after reconnect (after_seq) gives the same result, even with overlap', () => {
    const events = qaRun()
    const before = reduce(events.slice(0, 7))
    const replayed = reduce(events.slice(5), before) // overlaps by two events
    expect(replayed).toEqual(reduce(events))
  })
})
