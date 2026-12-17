/** Test helper: build a run's events in order, as the backend would send them. */
import type { RunEvent } from '../../shared/api/types.gen'

type WithoutHead<T> = T extends unknown ? Omit<T, 'run_id' | 'seq' | 'ts'> : never

export function numbered(...events: WithoutHead<RunEvent>[]): RunEvent[] {
  return events.map((event, index) => ({ ...event, run_id: 'run_1', seq: index + 1, ts: 1000 + index }) as RunEvent)
}

/** A run of samples/flows/qa_simple.json. */
export const qaRun = () =>
  numbered(
    { type: 'run_started', flow_id: 'flow_qa_simple' },
    { type: 'node_started', node_id: 'in' },
    { type: 'node_finished', node_id: 'in', outputs_preview: { question: 'Why?' }, duration_ms: 1 },
    { type: 'node_started', node_id: 'p1' },
    { type: 'node_finished', node_id: 'p1', outputs_preview: { prompt: [] }, duration_ms: 2 },
    { type: 'node_started', node_id: 'llm1' },
    { type: 'node_token', node_id: 'llm1', text: 'Blue light ' },
    { type: 'node_token', node_id: 'llm1', text: 'scatters.' },
    { type: 'node_finished', node_id: 'llm1', outputs_preview: { text: 'Blue light scatters.' }, duration_ms: 900, tokens: 12, cost_usd: 0.0001 },
    { type: 'node_started', node_id: 'out' },
    { type: 'node_finished', node_id: 'out', outputs_preview: { answer: 'Blue light scatters.' }, duration_ms: 0 },
    { type: 'run_finished', status: 'succeeded', outputs: { answer: 'Blue light scatters.' }, cost_usd: 0.0001 },
  )
