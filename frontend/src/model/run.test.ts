import { afterEach, expect, it, vi } from 'vitest'
import type { Recording, RecordedEvent } from '../shared/api/types.gen'
import { madeUpProject } from '../shared/test/project'
import { buildGraph } from './graph'
import { useRun } from './run'
import { useWorkspace } from './workspace'

const graph = buildGraph(madeUpProject([4]))
const events = (['call', 'return'] as const).map((kind, i) => ({
  n: i + 1, kind, name: 'f', file: 'part0/file0.py', line: 1, t_us: i * 1000, depth: 0, thread: 0, function: graph.functions[0].id,
})) as RecordedEvent[]
const recording = { id: 'rec_1', import_id: 'imp_1', command: 'python app.py', status: 'finished', dropped: 0, events: [] } as unknown as Recording

afterEach(() => {
  useRun.getState().reset()
  vi.unstubAllGlobals()
})

it('opens a saved recording with its events, which the server only sends when asked', async () => {
  // Like the real server: no events without the question.
  vi.stubGlobal('fetch', vi.fn(async (url: string) => Response.json({ ...recording, events: String(url).includes('events=true') ? events : [] })))
  useWorkspace.setState({ graph, importId: 'imp_1' })
  await useRun.getState().play(recording)
  expect(useRun.getState().error).toBeNull()
  expect(useRun.getState().script?.steps.map((s) => s.kind)).toEqual(['call', 'return'])
})
