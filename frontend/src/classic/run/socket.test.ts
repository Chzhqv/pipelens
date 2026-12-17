import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { FakeSocket } from '../test/fakeSocket'
import { qaRun } from '../test/fakeEvents'
import { emptyRun, runReducer } from './reducer'
import { type Connection, watchRun } from './socket'

function watch() {
  const seen = { view: emptyRun, states: [] as Connection[] }
  const stop = watchRun(
    'run_1',
    {
      lastSeq: () => seen.view.lastSeq,
      onEvent: (event) => (seen.view = runReducer(seen.view, event)),
      onConnection: (state) => seen.states.push(state),
    },
    { makeSocket: FakeSocket.make, delayMs: () => 100, maxAttempts: 3 },
  )
  return { seen, stop }
}

beforeEach(() => {
  FakeSocket.all = []
  vi.useFakeTimers()
})
afterEach(() => vi.useRealTimers())

describe('watchRun', () => {
  it('connects with after_seq=0 and stops after run_finished', async () => {
    const { seen } = watch()
    expect(FakeSocket.last().url).toMatch(/^ws:\/\/.*\/api\/runs\/run_1\/events\?after_seq=0$/)
    FakeSocket.last().send(...qaRun())
    await vi.advanceTimersByTimeAsync(10_000)
    expect(seen.view.status).toBe('succeeded')
    expect(seen.states.at(-1)).toBe('done')
    expect(FakeSocket.all).toHaveLength(1)
  })

  it('reconnects after a drop and asks only for what it has not seen', async () => {
    const { seen } = watch()
    const events = qaRun()
    FakeSocket.last().send(...events.slice(0, 7))
    FakeSocket.last().drop()
    await vi.advanceTimersByTimeAsync(100)
    expect(FakeSocket.last().url).toContain('after_seq=7')
    FakeSocket.last().send(...events.slice(7))
    expect(seen.view.nodes.llm1.text).toBe('Blue light scatters.')
    expect(seen.view.status).toBe('succeeded')
  })

  it('reconnects when events are missing', async () => {
    const { seen } = watch()
    const events = qaRun()
    FakeSocket.last().send(events[0], events[3])
    await vi.advanceTimersByTimeAsync(100)
    expect(seen.view.lastSeq).toBe(1)
    expect(FakeSocket.all).toHaveLength(2)
    expect(FakeSocket.last().url).toContain('after_seq=1')
  })

  it('gives up after several tries that bring nothing', async () => {
    const { seen } = watch()
    for (let i = 0; i < 4; i += 1) {
      FakeSocket.last().drop()
      await vi.advanceTimersByTimeAsync(100)
    }
    expect(FakeSocket.all).toHaveLength(4)
    expect(seen.states.at(-1)).toBe('lost')
  })

  it('does not retry a run the server does not know', async () => {
    const { seen } = watch()
    FakeSocket.last().drop(4404)
    await vi.advanceTimersByTimeAsync(10_000)
    expect(seen.states.at(-1)).toBe('no_such_run')
    expect(FakeSocket.all).toHaveLength(1)
  })

  it('stop() ends it for good', async () => {
    const { stop } = watch()
    stop()
    await vi.advanceTimersByTimeAsync(10_000)
    expect(FakeSocket.all).toHaveLength(1)
    expect(FakeSocket.last().closed).toBe(true)
  })
})
