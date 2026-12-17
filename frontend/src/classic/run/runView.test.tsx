// The whole run view with a fake backend: Run → form → events on the canvas → outputs.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { styleEdges } from '../canvas/edgeStyle'
import type { Flow } from '../../shared/api/types.gen'
import { useFlowStore } from '../store/flowStore'
import { FakeSocket } from '../test/fakeSocket'
import { qaRun } from '../test/fakeEvents'
import { formatCost } from './format'
import { parseInputs } from './inputs'
import { useRunStore } from './runStore'

const qa = JSON.parse(
  readFileSync(resolve(import.meta.dirname, '../../../../samples/flows/qa_simple.json'), 'utf8'),
) as Flow

let requests: { method: string; url: string; body?: unknown }[]
let refuseRun = false

function fakeBackend() {
  const answer = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    requests.push({ method, url, body: init?.body ? JSON.parse(init.body as string) : undefined })
    if (url === '/api/health') return answer({ status: 'ok' })
    if (url === '/api/runs') {
      const errors = [{ code: 'input_missing', message: 'Not connected.', node_id: 'llm1' }]
      return refuseRun ? answer({ errors }, 422) : answer({ run_id: 'run_1' }, 201)
    }
    if (url === '/api/runs/run_1/cancel') return answer({ run_id: 'run_1' }, 202)
    if (url === `/api/flows/${qa.id}` && method === 'GET') return answer(qa)
    return answer(method === 'GET' ? [] : qa)
  })
}

const node = (id: string) => screen.getByTestId(`node-${id}`)
const socket = () => FakeSocket.last()
const send = (from: number, to: number) => act(() => socket().send(...qaRun().slice(from, to)))

async function openAndRun() {
  render(<App />)
  act(() => useFlowStore.getState().load(qa, true))
  fireEvent.click(screen.getByRole('button', { name: 'Run' }))
  fireEvent.change(screen.getByRole('textbox', { name: 'question' }), { target: { value: 'Why?' } })
  fireEvent.click(screen.getByRole('button', { name: 'Start' }))
}

beforeEach(() => {
  requests = []
  refuseRun = false
  FakeSocket.all = []
  localStorage.clear()
  useRunStore.getState().clear()
  useRunStore.setState({ socketOptions: { makeSocket: FakeSocket.make } })
  useFlowStore.getState().newFlow()
  fakeBackend()
})
afterEach(() => vi.unstubAllGlobals())

describe('run view', () => {
  it('asks for inputs (prefilled with defaults), saves and starts the run', async () => {
    render(<App />)
    act(() => useFlowStore.getState().load(qa, true))
    fireEvent.click(screen.getByRole('button', { name: 'Run' }))
    expect(screen.getByRole('textbox', { name: 'question' })).toHaveValue('Why is the sky blue?')
    fireEvent.click(screen.getByRole('button', { name: 'Start' }))

    await waitFor(() => expect(FakeSocket.all).toHaveLength(1))
    const posted = requests.find((r) => r.url === '/api/runs')!.body
    expect(posted).toEqual({ flow: qa, inputs: { question: 'Why is the sky blue?' } })
    expect(requests.some((r) => r.method === 'PUT' && r.url === `/api/flows/${qa.id}`)).toBe(true)
  })

  it('lights up nodes, streams tokens and shows the outputs', async () => {
    await openAndRun()
    await waitFor(() => expect(FakeSocket.all).toHaveLength(1))

    send(0, 7)
    expect(node('in')).toHaveClass('node-done')
    expect(node('llm1')).toHaveClass('node-running')
    expect(node('llm1')).toHaveTextContent('Blue light')
    expect(node('out')).not.toHaveClass('node-done')
    expect(screen.getByTestId('run-status')).toHaveTextContent('Running')
    expect(screen.getByRole('button', { name: 'Run' })).toBeDisabled()

    send(7, 12)
    expect(node('llm1')).toHaveClass('node-done')
    expect(node('llm1')).toHaveTextContent('Blue light scatters.')
    expect(screen.getByTestId('run-status')).toHaveTextContent('Run succeeded')
    expect(screen.getByRole('region', { name: 'Run' })).toHaveTextContent('answerBlue light scatters.')
    expect(screen.queryByTestId('pulse')).not.toBeInTheDocument()
  })

  it('Stop asks the server to cancel and shows the cancelled run', async () => {
    await openAndRun()
    await waitFor(() => expect(FakeSocket.all).toHaveLength(1))
    send(0, 6)
    expect(screen.getByTestId('pulse')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Stop' }))
    await waitFor(() => expect(requests.some((r) => r.url === '/api/runs/run_1/cancel')).toBe(true))
    const head = { run_id: 'run_1', ts: 0 }
    act(() =>
      socket().send(
        { ...head, seq: 7, type: 'node_skipped', node_id: 'llm1', reason: 'cancelled' },
        { ...head, seq: 8, type: 'run_finished', status: 'cancelled' },
      ),
    )
    expect(node('llm1')).toHaveClass('node-skipped')
    expect(screen.getByTestId('run-status')).toHaveTextContent('Run cancelled')
  })

  it('replays the run after a page reload', async () => {
    localStorage.setItem('pipelens.lastFlow', qa.id)
    localStorage.setItem('pipelens.lastRun', JSON.stringify({ runId: 'run_1', flowId: qa.id }))
    render(<App />)

    await waitFor(() => expect(FakeSocket.all.length).toBeGreaterThan(0))
    expect(socket().url).toContain('after_seq=0')
    send(0, 7)
    expect(node('p1')).toHaveClass('node-done')
    expect(node('llm1')).toHaveClass('node-running')
  })

  it('lets you start over when the connection is lost', async () => {
    await openAndRun()
    await waitFor(() => expect(FakeSocket.all).toHaveLength(1))
    act(() => useRunStore.setState({ connection: 'lost' }))
    expect(screen.getByTestId('run-status')).toHaveTextContent('Lost connection')
    expect(screen.getByRole('button', { name: 'Run' })).toBeEnabled()
    fireEvent.click(screen.getByRole('button', { name: 'Clear run' }))
    expect(screen.getByRole('region', { name: 'Run' })).toHaveTextContent('No run yet')
  })

  it('paints the nodes when the server refuses the run', async () => {
    refuseRun = true
    await openAndRun()
    await waitFor(() => expect(node('llm1')).toHaveClass('node-invalid'))
    expect(FakeSocket.all).toHaveLength(0)
  })
})

describe('edges and inputs', () => {
  it('animates only edges that carried a value', () => {
    useFlowStore.getState().load(qa, true)
    const { edges } = useFlowStore.getState()
    const done = (outputs: Record<string, unknown>) => ({ status: 'done' as const, text: '', outputs })
    const styled = styleEdges(edges, [], { in: done({ question: 'q' }), p1: done({}) })
    expect(styled.map((e) => e.animated ?? false)).toEqual([true, false, false])
  })

  it('never shows a real cost as zero', () => {
    expect(formatCost(0.0000361)).toBe('$0.000036')
    expect(formatCost(0.0000004)).toBe('$0.00000040')
    expect(formatCost(0.1234)).toBe('$0.1234')
  })

  it('reads typed inputs by field type', () => {
    const fields = [
      { name: 'a', type: 'text' as const },
      { name: 'b', type: 'json' as const },
      { name: 'c', type: 'bool' as const },
      { name: 'd', type: 'json' as const },
    ]
    expect(parseInputs(fields, { a: '5', b: '{"x": 1}', c: 'true', d: '' })).toEqual({
      values: { a: '5', b: { x: 1 }, c: true },
      errors: {},
    })
    expect(parseInputs(fields.slice(1, 2), { b: 'oops' }).errors).toHaveProperty('b')
  })
})
