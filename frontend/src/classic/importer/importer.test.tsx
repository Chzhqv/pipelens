// The importer UI with a fake backend: import → read-only map → source → "Make runnable".
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { styleEdges } from '../canvas/edgeStyle'
import type { Flow } from '../../shared/api/types.gen'
import { useFlowStore } from '../store/flowStore'
import { useUiStore } from '../store/uiStore'
import { projectName, useImportStore } from './importStore'
import { BEST_GUESS_TEXT, NO_ENTRY_TEXT } from './MapBanner'
import { runImport } from './runImport'

const sample = (name: string) =>
  JSON.parse(readFileSync(resolve(import.meta.dirname, `../../../../samples/flows/${name}`), 'utf8')) as Flow
const map = sample('map_support_bot.json')
const pipeline: Flow = { ...sample('qa_simple.json'), id: 'flow_made', meta: { mode: 'pipeline', origin: 'import', import_id: 'imp_example' } }

const view = {
  id: 'imp_example',
  status: 'done',
  source: '/home/me/code/support_bot',
  warnings: ['bad.py: syntax error on line 3'],
  no_entry_points: true,
  flow: map,
  error: null,
}

let requests: { method: string; url: string; body?: unknown }[]
/** Answers for GET /api/imports/imp_example, used one after another; the last one repeats. */
let importAnswers: object[]

function fakeBackend() {
  const answer = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    requests.push({ method, url, body: init?.body ? JSON.parse(init.body as string) : undefined })
    if (url === '/api/health') return answer({ status: 'ok' })
    if (url === '/api/imports') return answer({ import_id: 'imp_example' }, 202)
    if (url === '/api/imports/imp_example/make-runnable') return answer(pipeline, 201)
    if (url.startsWith('/api/imports/imp_example/source')) {
      const start = Number(new URL(url, 'http://x').searchParams.get('start'))
      return answer({ file: 'f.py', start, end: start + 5, lines: ['a', 'b', 'c', 'def f():', 'e', 'f'] })
    }
    if (url === '/api/imports/imp_example') return answer(importAnswers.length > 1 ? importAnswers.shift() : importAnswers[0])
    if (url === '/api/flows/validate') return answer({ ok: false, errors: [{ code: 'input_missing', message: 'Wire me.', node_id: 'p1' }] })
    return answer([])
  })
}

const store = () => useFlowStore.getState()
const posted = (url: string) => requests.find((r) => r.method === 'POST' && r.url === url)?.body

async function importFolder() {
  render(<App />)
  fireEvent.click(screen.getByRole('button', { name: 'Import' }))
  fireEvent.change(screen.getByRole('textbox', { name: 'Folder path' }), { target: { value: ' /home/me/code/support_bot ' } })
  fireEvent.click(screen.getByRole('dialog').querySelector('button[type="submit"]')!)
  await screen.findByRole('note', {}, { timeout: 4000 })
}

beforeEach(() => {
  requests = []
  importAnswers = [view]
  localStorage.clear()
  useImportStore.setState({ views: {} })
  useUiStore.setState({ importOpen: false })
  store().newFlow()
  fakeBackend()
})
afterEach(() => vi.unstubAllGlobals())

describe('importing', () => {
  it('posts the request, waits, and opens the map read-only with its banner', async () => {
    importAnswers = [{ ...view, status: 'parsing', flow: null }, view]
    await importFolder()

    expect(posted('/api/imports')).toEqual({ path: '/home/me/code/support_bot', include_snippets: false })
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(screen.getByRole('note')).toHaveTextContent(BEST_GUESS_TEXT)
    expect(screen.getByRole('note')).toHaveTextContent(NO_ENTRY_TEXT)
    expect(screen.getByRole('note')).toHaveTextContent('bad.py: syntax error on line 3')
    expect(screen.getByTestId('node-s_classify')).toHaveTextContent('LLM call')
    expect(screen.queryByRole('button', { name: 'Run' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save' })).toBeDisabled()
    expect(localStorage.getItem('pipelens.lastFlow')).toBe(map.id)
  })

  it('lays the map out left to right', async () => {
    await importFolder()
    const x = Object.fromEntries(store().nodes.map((n) => [n.id, n.position.x]))
    for (const edge of store().edges) expect(x[edge.source]).toBeLessThan(x[edge.target])
  })

  it('sends a git URL, the snippets box and the python path', async () => {
    render(<App />)
    fireEvent.click(screen.getByRole('button', { name: 'Import' }))
    fireEvent.click(screen.getByRole('radio', { name: 'Git URL' }))
    fireEvent.change(screen.getByRole('textbox', { name: 'Git URL' }), { target: { value: 'https://x/y.git' } })
    fireEvent.click(screen.getByRole('checkbox', { name: /Include code snippets/ }))
    fireEvent.change(screen.getByRole('textbox', { name: /Python path/ }), { target: { value: '/venv/bin/python' } })
    fireEvent.click(screen.getByRole('dialog').querySelector('button[type="submit"]')!)
    await waitFor(() => expect(posted('/api/imports')).toBeDefined())
    expect(posted('/api/imports')).toEqual({ git_url: 'https://x/y.git', include_snippets: true, python_path: '/venv/bin/python' })
  })

  it('shows why an import failed', async () => {
    importAnswers = [{ ...view, status: 'failed', flow: null, error: 'Too many files.' }]
    render(<App />)
    fireEvent.click(screen.getByRole('button', { name: 'Import' }))
    fireEvent.change(screen.getByRole('textbox', { name: 'Folder path' }), { target: { value: '/big' } })
    fireEvent.click(screen.getByRole('dialog').querySelector('button[type="submit"]')!)
    expect(await screen.findByText('Too many files.')).toBeInTheDocument()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
  })

  it('stops polling and opens nothing once cancelled', async () => {
    importAnswers = [{ ...view, status: 'naming', flow: null }]
    const abort = new AbortController()
    const seen: string[] = []
    const onStatus = (status: string) => {
      seen.push(status)
      if (seen.length === 2) abort.abort()
    }
    const before = store().doc.id
    await runImport({ path: '/p', include_snippets: false }, { onStatus, signal: abort.signal, pollMs: 1 })
    expect(seen).toEqual(['naming', 'naming'])
    expect(store().doc.id).toBe(before)
  })

  it('opens nothing when it is cancelled while the map is laid out', async () => {
    const abort = new AbortController()
    const before = store().doc.id
    await runImport({ path: '/p', include_snippets: false }, { onStatus: () => abort.abort(), signal: abort.signal, pollMs: 1 })
    expect(store().doc.id).toBe(before)
  })
})

describe('a map', () => {
  it('cannot be edited, and moving things around is not an unsaved change', () => {
    store().load(map, true)
    store().remove(['s_main'], ['c1'])
    store().addNode('llm', { x: 0, y: 0 })
    store().updateNode('s_main', { label: 'changed' })
    store().rename('changed')
    expect(store().toFlow()).toEqual(map)
    store().moveNodes({ s_main: { x: 5, y: 5 } })
    expect(store().dirty).toBe(false)
  })

  it('draws calls as arrows, dashed when uncertain', () => {
    store().load(map, true)
    const edges = styleEdges(store().edges, [], undefined)
    expect(edges.every((e) => e.markerEnd)).toBe(true)
    expect(edges.map((e) => e.className?.includes('edge-uncertain'))).toEqual([false, false, true, true])
  })

  it('shows the source lines of the selected step, marking the referenced ones', async () => {
    render(<App />)
    act(() => store().load(map, true))
    act(() => store().select('s_classify'))

    const panel = await screen.findByRole('region', { name: 'Source' })
    await waitFor(() => expect(panel).toHaveTextContent('def f():'))
    expect(requests.map((r) => r.url)).toContain('/api/imports/imp_example/source?file=support_bot%2Fclassify.py&start=9&end=34')
    const marked = [...panel.querySelectorAll('.source-line.marked')].map((line) => line.textContent)
    expect(marked).toEqual(['12def f():', '13e', '14f'])
    expect(panel.querySelector('.line-number')).toHaveTextContent('9')
  })
})

describe('make runnable', () => {
  it('warns, sends the selected steps and opens the new pipeline', async () => {
    await importFolder()
    expect(screen.getByRole('button', { name: 'Make runnable' })).toBeDisabled()
    act(() =>
      useFlowStore.setState((s) => ({
        nodes: s.nodes.map((n) => ({ ...n, selected: n.id === 's_classify' || n.id === 's_answer' })),
      })),
    )
    fireEvent.click(screen.getByRole('button', { name: 'Make runnable' }))
    const dialog = screen.getByRole('dialog', { name: 'Make runnable' })
    expect(dialog).toHaveTextContent('Running these steps will run code from support_bot on your machine without a sandbox.')
    expect(dialog).not.toHaveTextContent(/environment variables|API keys/)
    expect(posted('/api/imports/imp_example/make-runnable')).toBeUndefined()

    fireEvent.click(screen.getByRole('button', { name: 'Create flow' }))
    await waitFor(() => expect(store().doc.id).toBe('flow_made'))
    expect(posted('/api/imports/imp_example/make-runnable')).toEqual({ step_ids: ['s_classify', 's_answer'] })
    expect(screen.getByRole('button', { name: 'Run' })).toBeEnabled()
    expect(screen.queryByRole('note')).not.toBeInTheDocument()
    await waitFor(() => expect(screen.getByTestId('node-p1')).toHaveClass('node-invalid'))
  })

  it('names the project from a path or a git URL', () => {
    expect(projectName('/home/me/code/support_bot/')).toBe('support_bot')
    expect(projectName('https://github.com/org/tool.git')).toBe('tool')
    expect(projectName('git@github.com:org/tool.git')).toBe('tool')
  })
})
