// M9: empty states, error messages, backend down, examples and loading states.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '../shared/api/client'
import App from './App'
import { useBackendStore } from './backend/backendStore'
import { refusalReason } from './canvas/connect'
import { EMPTY_CANVAS_TEXT } from './canvas/EmptyHint'
import type { Flow } from '../shared/api/types.gen'
import { runImport } from './importer/runImport'
import { describeError, UNREACHABLE } from './notify/describeError'
import { useToastStore } from './notify/toastStore'
import { useRunStore } from './run/runStore'
import { useFlowStore } from './store/flowStore'
import { useUiStore } from './store/uiStore'
import { FakeSocket } from './test/fakeSocket'

const sample = (name: string) =>
  JSON.parse(readFileSync(resolve(import.meta.dirname, `../../../samples/flows/${name}.json`), 'utf8')) as Flow
const qa = sample('qa_simple')
const examples = [
  { name: 'qa_simple', title: 'Simple Q&A', description: 'Ask a model.', mode: 'pipeline' },
  { name: 'map_support_bot', title: 'support_bot', description: 'A map.', mode: 'map' },
]

const store = () => useFlowStore.getState()
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })

let requests: string[]
/** Set to make every request fail the way the Vite proxy does without a backend. */
let down: boolean
/** Answers that replace the normal ones, keyed by "METHOD url". */
let special: Record<string, () => Response | Promise<Response>>

function fakeBackend() {
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${url}`
    requests.push(key)
    if (down) return new Response('', { status: 500 })
    if (special[key]) return special[key]()
    if (url === '/api/health') return json({ status: 'ok' })
    if (url === '/api/examples') return json(examples)
    if (url.startsWith('/api/examples/')) return json(sample(url.split('/').at(-1)!))
    if (url === '/api/flows/validate') return json({ ok: true, errors: [] })
    if (url === '/api/flows' && !init?.method) return json([])
    if (url === `/api/flows/${qa.id}`) return json(qa)
    if (url.startsWith('/api/flows')) return json(qa, 201)
    return json({ detail: 'Not here.' }, 404)
  })
}

const toasts = () => useToastStore.getState().toasts.map((t) => t.message)
const button = (name: string) => within(screen.getByRole('banner')).getByRole('button', { name })

/** Render and wait until the page has finished talking to the backend. */
async function openApp() {
  render(<App />)
  await waitFor(() => expect(useBackendStore.getState().status).not.toBe('checking'))
}

beforeEach(() => {
  requests = []
  down = false
  special = {}
  localStorage.clear()
  FakeSocket.all = []
  useToastStore.getState().clear()
  useUiStore.setState({ importOpen: false })
  useBackendStore.setState({ status: 'checking', reason: '' })
  useRunStore.getState().clear()
  useRunStore.setState({ starting: false, socketOptions: { makeSocket: FakeSocket.make } })
  store().newFlow()
  fakeBackend()
})
afterEach(() => vi.unstubAllGlobals())

describe('empty states', () => {
  it('tells a first-time user where to start, until there is a node', async () => {
    await openApp()
    expect(screen.getByTestId('empty-hint')).toHaveTextContent(EMPTY_CANVAS_TEXT)
    expect(screen.getByRole('region', { name: 'Run' })).toHaveTextContent('No run yet')
    expect(button('Run')).toBeDisabled()
    expect(await screen.findByRole('option', { name: 'No saved flows yet' })).toBeDisabled()

    fireEvent.click(screen.getByRole('button', { name: 'LLM' }))
    expect(screen.queryByTestId('empty-hint')).not.toBeInTheDocument()
    expect(button('Run')).toBeEnabled()
  })

  it('opens the import dialog from the empty canvas', async () => {
    await openApp()
    fireEvent.click(screen.getByRole('button', { name: 'Import a project' }))
    expect(screen.getByRole('dialog', { name: 'Import a project' })).toBeInTheDocument()
  })
})

describe('errors', () => {
  it.each([
    [new ApiError('x', 0, null), UNREACHABLE],
    [new ApiError('x', 500, ''), UNREACHABLE],
    [new ApiError('x', 500, 'Internal Server Error'), 'The backend had an internal error. Its terminal has the details.'],
    [new ApiError('x', 404, { detail: 'No such import.' }), 'No such import.'],
    [new ApiError('x', 422, { detail: [{ loc: ['body', 'path'], msg: 'Field required' }] }), 'path: Field required'],
    [new ApiError('x', 418, ''), 'The backend answered 418.'],
    [new Error('Too many files.'), 'Too many files.'],
  ])('reads %o', (error, text) => {
    expect(describeError(error)).toBe(text)
  })

  it('shows a failed action as a toast that can be dismissed', async () => {
    special['POST /api/flows'] = () => json({ detail: 'The disk is full.' }, 507)
    await openApp()
    fireEvent.click(screen.getByRole('button', { name: 'LLM' }))
    fireEvent.click(button('Save'))
    const toast = await screen.findByRole('alert')
    expect(toast).toHaveTextContent('Saving failed: The disk is full.')
    fireEvent.click(within(toast).getByRole('button', { name: 'Dismiss' }))
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })

  it('puts a list of flow problems in the Problems panel', async () => {
    special['POST /api/flows'] = () => json({ errors: [{ code: 'bad_settings', message: 'Bad field name.' }] }, 422)
    await openApp()
    fireEvent.click(screen.getByRole('button', { name: 'LLM' }))
    fireEvent.click(button('Save'))
    expect(await screen.findByRole('region', { name: 'Problems' })).toHaveTextContent('Bad field name.')
    expect(toasts()).toEqual(['Saving was refused. See the Problems panel.'])
  })

  it('says the backend is down, and Retry brings back the last flow', async () => {
    down = true
    localStorage.setItem('pipelens.lastFlow', qa.id)
    await openApp()
    const banner = screen.getByRole('alert')
    expect(banner).toHaveTextContent('Backend down.')
    expect(banner).toHaveTextContent(UNREACHABLE)
    expect(screen.getByTestId('backend-status')).toHaveTextContent('backend down')
    expect(localStorage.getItem('pipelens.lastFlow')).toBe(qa.id) // not forgotten

    down = false
    fireEvent.click(within(banner).getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(store().doc.id).toBe(qa.id))
    expect(screen.queryByText('Backend down.')).not.toBeInTheDocument()
  })

  it('Retry never replaces work in progress', async () => {
    down = true
    localStorage.setItem('pipelens.lastFlow', qa.id)
    await openApp()
    fireEvent.click(screen.getByRole('button', { name: 'LLM' }))
    down = false
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    await waitFor(() => expect(useBackendStore.getState().status).toBe('ok'))
    expect(store().nodes.map((n) => n.type)).toEqual(['llm'])
  })

  it('says why an edge is refused, whichever end the drag started from', () => {
    const input = store().addNode('input', { x: 0, y: 0 })
    const code = store().addNode('code', { x: 0, y: 0 })
    store().updateNode(code, { inputs: [{ name: 'docs', type: 'documents' }] })
    const out = { nodeId: input, id: 'question', type: 'source' as const }
    const into = { nodeId: code, id: 'docs', type: 'target' as const }
    const why = (from: typeof out | typeof into, to: typeof out | typeof into) =>
      refusalReason(store().nodes, store().edges, from, to)
    expect(why(out, into)).toBe('Cannot connect text to documents.')
    expect(why(into, out)).toBe('Cannot connect text to documents.')
    expect(why(out, out)).toBe('Connect an output port to an input port.')
  })
})

describe('examples', () => {
  const choose = async (name: string) => {
    const menu = within(screen.getByRole('banner')).getByRole('combobox', { name: 'Open example' })
    await waitFor(() => expect(menu.querySelectorAll('option')).toHaveLength(3))
    fireEvent.change(menu, { target: { value: name } })
  }

  it('opens a pipeline as a new unsaved copy', async () => {
    await openApp()
    await choose('qa_simple')
    await waitFor(() => expect(store().nodes).toHaveLength(4))
    expect(store().doc.id).not.toBe(qa.id)
    expect(store().doc.name).toBe(qa.name)
    expect(store().dirty).toBe(true)

    fireEvent.click(button('Save'))
    await waitFor(() => expect(requests).toContain('POST /api/flows'))
  })

  it('opens a map to look at, without source or "Make runnable"', async () => {
    await openApp()
    await choose('map_support_bot')
    await waitFor(() => expect(store().doc.meta?.mode).toBe('map'))
    expect(store().doc.meta?.import_id).toBeNull()
    expect(store().dirty).toBe(false)
    expect(screen.getByRole('note')).not.toHaveTextContent('Make runnable')
    act(() => store().select(store().nodes[0].id))
    expect(screen.queryByRole('region', { name: 'Source' })).not.toBeInTheDocument()
    expect(requests.some((r) => r.includes('/api/imports'))).toBe(false)
  })
})

describe('loading states', () => {
  it('shows "Starting…" and blocks a second start until the server answers', async () => {
    let answer: (r: Response) => void = () => {}
    special['POST /api/runs'] = () => new Promise<Response>((resolve) => (answer = resolve))
    await openApp()
    act(() => store().load(qa, true))
    fireEvent.click(button('Run'))
    fireEvent.click(screen.getByRole('button', { name: 'Start' }))
    expect(button('Starting…')).toBeDisabled()
    await waitFor(() => expect(requests).toContain('POST /api/runs'))
    await act(async () => answer(json({ run_id: 'run_1' }, 201)))
    await waitFor(() => expect(button('Run')).toBeDisabled()) // now because it is running
    expect(screen.getByRole('region', { name: 'Run' })).toHaveTextContent('Waiting for the first event')
  })

  it('offers to reconnect to a lost run', async () => {
    await openApp()
    act(() => store().load(qa, true))
    act(() => useRunStore.getState().attach('run_1', qa.id))
    act(() => useRunStore.setState({ connection: 'lost' }))
    fireEvent.click(screen.getByRole('button', { name: 'Reconnect' }))
    expect(FakeSocket.all).toHaveLength(2)
    expect(FakeSocket.last().url).toContain('/api/runs/run_1/events?after_seq=0')
  })

  const poll = (failures: number) => {
    let left = failures
    special['POST /api/imports'] = () => json({ import_id: 'i' }, 202)
    special['GET /api/imports/i'] = () =>
      left-- > 0 ? new Response('', { status: 502 }) : json({ id: 'i', status: 'failed', error: 'done polling' })
    return runImport(
      { path: '/p', include_snippets: false },
      { onStatus: () => {}, signal: new AbortController().signal, pollMs: 1 },
    )
  }

  it('keeps polling an import through a short outage, but not forever', async () => {
    await expect(poll(3)).rejects.toThrow('done polling')
    await expect(poll(4)).rejects.toThrow('→ 502')
  })
})

describe('leaving the page', () => {
  it('asks only when there are unsaved changes', async () => {
    await openApp()
    const leave = () => {
      const event = new Event('beforeunload', { cancelable: true })
      window.dispatchEvent(event)
      return event.defaultPrevented
    }
    expect(leave()).toBe(false)
    fireEvent.click(screen.getByRole('button', { name: 'LLM' }))
    expect(leave()).toBe(true)
  })
})
