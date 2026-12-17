// Maps of other languages (plan "walkthrough stage 3", L2): neutral texts, the language badge,
// the unresolved-call count, Make runnable limits and Record a run kept to Python, with a fake backend.
// The map is the backend's real TypeScript sample map (backend/tests/importer/test_typescript.py writes it).
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import type { Flow } from '../../shared/api/types.gen'
import { useFlowStore } from '../store/flowStore'
import { useUiStore } from '../store/uiStore'
import rsMap from './fixtures/support_bot_rs.map.json'
import tsMap from './fixtures/support_bot_ts.map.json'
import { useImportStore } from './importStore'
import { canRecord, notRunnableText, SUPPORTED_LANGUAGES_TEXT, unresolvedText, whyNotRunnable } from './languages'
import { BEST_GUESS_TEXT } from './MapBanner'

const map = tsMap as Flow
const NOT_RUNNABLE = 'TypeScript code cannot run in pipelens yet. Only its LLM and HTTP calls can be made runnable.'
let language: string | undefined

function fakeBackend() {
  const answer = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
  vi.stubGlobal('fetch', async (url: string) => {
    if (url === '/api/health') return answer({ status: 'ok' })
    if (url === '/api/imports/imp_ts') {
      const view = { id: 'imp_ts', status: 'done', source: '/x/support_bot_ts', warnings: [], no_entry_points: false, flow: map, error: null }
      return answer(language === undefined ? view : { ...view, language })
    }
    if (url === '/api/imports/imp_rs') {
      const view = { id: 'imp_rs', status: 'done', source: '/x/support_bot_rs', warnings: [], no_entry_points: false, flow: rsMap, error: null }
      return answer({ ...view, language: 'rust' })
    }
    return answer([])
  })
}

const node = (id: string) => screen.getByTestId(`node-${id}`)
const select = (...ids: string[]) =>
  act(() => useFlowStore.setState((s) => ({ nodes: s.nodes.map((n) => ({ ...n, selected: ids.includes(n.id) })) })))

async function openMap() {
  render(<App />)
  act(() => useFlowStore.getState().load(map, true))
  await screen.findByRole('button', { name: 'Walkthrough' })
}

beforeEach(() => {
  language = 'typescript'
  localStorage.clear()
  useImportStore.setState({ views: {} })
  useUiStore.setState({ importOpen: false })
  useFlowStore.getState().newFlow()
  fakeBackend()
})
afterEach(() => vi.unstubAllGlobals())

describe('texts', () => {
  it('the banner no longer says the map is Python', async () => {
    expect(BEST_GUESS_TEXT).toBe(
      "This map is a best guess. Code can call things in ways parsing cannot see (dynamic calls, reflection, macros), so some calls may be missing or wrong. Dashed edges are uncertain. Arrows mean 'calls', not data.",
    )
    await openMap()
    expect(screen.getByRole('note')).toHaveTextContent(BEST_GUESS_TEXT)
  })

  it('the import dialog is "Import a project" and lists the languages', () => {
    render(<App />)
    fireEvent.click(screen.getByRole('button', { name: 'Import a project' }))
    const dialog = screen.getByRole('dialog', { name: 'Import a project' })
    expect(within(dialog).getByRole('heading')).toHaveTextContent('Import a project')
    expect(dialog).toHaveTextContent(SUPPORTED_LANGUAGES_TEXT)
    for (const name of ['Python', 'TypeScript', 'JavaScript', '.tsx', '.cjs']) expect(SUPPORTED_LANGUAGES_TEXT).toContain(name)
  })
})

describe('steps of a TypeScript map', () => {
  it('each step has a language badge', async () => {
    await openMap()
    expect(node('s_1').querySelector('.lang-badge')).toHaveTextContent('TypeScript') // handleTicket
    expect(node('s_11').querySelector('.lang-badge')).toHaveTextContent('JavaScript') // findOrderId in orderId.cjs
    expect(document.querySelectorAll('.lang-badge')).toHaveLength(map.nodes.length)
  })

  it('a step says how many calls could not be traced, and only when there are some', async () => {
    await openMap()
    expect(node('s_3')).toHaveTextContent('4 calls could not be traced') // normalise
    expect(node('s_13')).toHaveTextContent('1 call could not be traced') // POST /tickets
    expect(node('s_1')).not.toHaveTextContent('could not be traced')
    expect(unresolvedText(3)).toBe('3 calls could not be traced')
  })

  it('Make runnable is disabled for TypeScript function steps, with the backend\'s words', async () => {
    await openMap()
    const button = screen.getByRole('button', { name: 'Make runnable' })
    select('s_2') // classifyTicket: an LLM call
    expect(button).toBeEnabled()
    select('s_2', 's_1') // and handleTicket: a function
    expect(button).toBeDisabled()
    expect(screen.getByRole('note')).toHaveTextContent(NOT_RUNNABLE)
    select('s_11')
    expect(button).toBeDisabled()
    expect(screen.getByRole('note')).toHaveTextContent(notRunnableText('javascript'))
    select('s_14') // fetchOrderStatus: an HTTP call
    expect(button).toBeEnabled()
  })

  it('Python steps (no language field) stay runnable', () => {
    const step = map.nodes.find((n) => n.id === 's_1')!
    const python = { ...step, settings: { ...step.settings, language: undefined } } as typeof step
    expect(whyNotRunnable(step)).toBe(NOT_RUNNABLE)
    expect(whyNotRunnable(python)).toBeNull()
  })
})

describe('steps of a Rust map', () => {
  // backend/tests/importer/test_rust.py writes this map from samples/support_bot_rs
  const rust = rsMap as Flow
  const RUST_NOT_RUNNABLE = 'Rust code cannot run in pipelens yet. Only its LLM and HTTP calls can be made runnable.'

  async function openRustMap() {
    render(<App />)
    act(() => useFlowStore.getState().load(rust, true))
    await screen.findByRole('button', { name: 'Walkthrough' })
  }

  it('each step has the Rust badge', async () => {
    await openRustMap()
    expect(node('s_14').querySelector('.lang-badge')).toHaveTextContent('Rust') // main
    expect(document.querySelectorAll('.lang-badge')).toHaveLength(rust.nodes.length)
    expect([...document.querySelectorAll('.lang-badge')].every((b) => b.textContent === 'Rust')).toBe(true)
    expect(SUPPORTED_LANGUAGES_TEXT).toContain('Rust (.rs)')
  })

  it('Make runnable takes its LLM and HTTP steps and refuses its functions', async () => {
    await openRustMap()
    const button = screen.getByRole('button', { name: 'Make runnable' })
    select('s_13', 's_16') // classify_ticket (LLM) and fetch_order_status (HTTP)
    expect(button).toBeEnabled()
    select('s_2') // Bot::handle_ticket: a function
    expect(button).toBeDisabled()
    expect(screen.getByRole('note')).toHaveTextContent(RUST_NOT_RUNNABLE)
    expect(notRunnableText('rust')).toBe(RUST_NOT_RUNNABLE)
  })
})

describe('Record a run stays Python-only', () => {
  it('is hidden for a TypeScript map', async () => {
    await openMap()
    await waitFor(() => expect(useImportStore.getState().views.imp_ts?.language).toBe('typescript'))
    expect(screen.queryByRole('button', { name: 'Record a run' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Walkthrough' })).toBeInTheDocument() // the walkthrough works for every language
  })

  it('is shown for a map with Python steps', async () => {
    language = 'mixed'
    await openMap()
    expect(await screen.findByRole('button', { name: 'Record a run' })).toBeInTheDocument()
    expect([undefined, 'python', 'mixed'].map(canRecord)).toEqual([true, true, true])
    expect(['typescript', 'javascript', 'rust', 'rust+typescript'].map(canRecord)).toEqual([false, false, false, false])
  })
})
