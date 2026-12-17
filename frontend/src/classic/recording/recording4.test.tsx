// Stage 4 (plan "walkthrough stage 4", D4.4): recording TypeScript/JavaScript and Rust maps, with a fake backend.
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { styleEdges } from '../canvas/edgeStyle'
import { groupEdges } from '../canvas/groupEdges'
import type { Flow } from '../../shared/api/types.gen'
import type { ImportView } from '../../shared/api/imports'
import rsFixture from '../importer/fixtures/support_bot_rs.map.json'
import tsFixture from '../importer/fixtures/support_bot_ts.map.json'
import { useImportStore } from '../importer/importStore'
import { recordableLanguages } from '../importer/languages'
import { useFlowStore } from '../store/flowStore'
import { badges, RECORDED_NOTE } from '../tour/player'
import { useTourStore } from '../tour/tourStore'
import { isMissedEdge } from './overlay'
import { BUILD_WARNING, NODE_HINT, RUN_WARNING } from './RecordDialog'
import { describeRecording, resetRecordings, statusLine, useRecordingStore } from './recordingStore'
import { binsFromRefusal } from './types'
import type { Overlay, RecordedStop, RecordedTour, Recording } from './types'

const BASE = '/api/imports/imp_test/recordings'
const withId = (fixture: unknown): Flow => {
  const flow = fixture as Flow
  return { ...flow, meta: { ...flow.meta!, import_id: 'imp_test' } }
}
const tsMap = withId(tsFixture)
const rsMap = withId(rsFixture)

const view = (map: Flow, extra: Partial<ImportView>): ImportView => ({
  id: 'imp_test', status: 'done', source: '/x/support_bot', warnings: [], no_entry_points: false, flow: map, error: null, ...extra,
})

const recording = (extra: Partial<Recording>): Recording => ({
  id: 'rec_000000000001', import_id: 'imp_test', language: 'node', command: 'node src/cli.ts Where is my order 1234?',
  env_names: [], previews: false, status: 'finished', exit_code: 0, started_at: '2026-12-10T09:00:00Z', duration_ms: 900,
  event_count: 20, dropped: 0, note: null, stderr_tail: null, events: [], ...extra,
})

let requests: { method: string; url: string; body?: unknown }[]
let currentView: ImportView
let recordings: Recording[]
/** What POST answers; by default a running recording made from the body. */
let startAnswer: { status: number; body: unknown } | null
/** Statuses GET of the new recording goes through, one per poll; the last one stays. */
let states: Partial<Recording>[]
let tour: RecordedTour
let overlay: Overlay

function fakeBackend() {
  const answer = (body: unknown, status = 200) => new Response(body === undefined ? null : JSON.stringify(body), { status })
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    requests.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : undefined })
    if (url === '/api/health') return answer({ status: 'ok' })
    if (url === '/api/imports/imp_test') return answer(currentView)
    if (url === '/api/imports/imp_test/tour/starts') return answer([])
    if (url.startsWith('/api/imports/imp_test/source')) return answer({ file: 'x', start: 1, end: 1, lines: ['x'] })
    if (url === BASE && method === 'GET') return answer(recordings)
    if (url === BASE && method === 'POST') {
      if (startAnswer) return answer(startAnswer.body, startAnswer.status)
      const body = JSON.parse(String(init!.body))
      const made = recording({ id: 'rec_new000000001', command: body.command, status: body.language === 'rust' ? 'building' : 'running', exit_code: null, duration_ms: null, event_count: 0, language: body.language ?? 'python' })
      recordings = [made, ...recordings]
      return answer(made, 201)
    }
    const one = url.match(/^\/api\/imports\/imp_test\/recordings\/(\w+)(\/\w+)?$/)
    if (one) {
      const [, id, tail] = one
      const index = recordings.findIndex((r) => r.id === id)
      if (index < 0) return answer({ detail: 'not found' }, 404)
      if (tail === '/tour') return answer({ ...tour, recording_id: id })
      if (tail === '/overlay') return answer({ ...overlay, recording_id: id })
      if (tail === '/stop') {
        recordings[index] = { ...recordings[index], status: 'stopped', duration_ms: 1000, note: 'Stopped by you.' }
        return answer(recordings[index])
      }
      if (id === 'rec_new000000001' && states.length > 0) recordings[index] = { ...recordings[index], ...(states.length > 1 ? states.shift() : states[0]) }
      return answer(recordings[index])
    }
    return answer([])
  })
}

const flow = () => useFlowStore.getState()
const player = () => useTourStore.getState()
const dialog = () => screen.getByRole('dialog', { name: 'Record a run' })
const bar = () => screen.getByRole('toolbar', { name: 'Walkthrough' })
const panel = () => screen.getByRole('region', { name: 'Walkthrough' })
const posts = () => requests.filter((r) => r.method === 'POST')

function openMap(map: Flow, extra: Partial<ImportView>) {
  currentView = view(map, extra)
  useImportStore.getState().remember(currentView)
  render(<App />)
  act(() => flow().load(map, true))
}

function openDialog(map: Flow, extra: Partial<ImportView>) {
  openMap(map, extra)
  fireEvent.click(screen.getByRole('button', { name: 'Record a run' }))
  return dialog()
}

const useRecordingStoreList = () => useRecordingStore.getState().list
const trust = (box: HTMLElement) => within(box).getByRole('checkbox', { name: /I trust this project/ })

beforeEach(() => {
  requests = []
  recordings = []
  startAnswer = null
  states = []
  tour = tsTour()
  overlay = tsOverlay()
  localStorage.clear()
  useImportStore.setState({ views: {} })
  resetRecordings()
  player().close()
  flow().newFlow()
  fakeBackend()
})
afterEach(() => {
  player().close()
  resetRecordings()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('which maps offer Record a run', () => {
  it('follows the recordable list, and falls back to the language of an older backend', () => {
    expect(recordableLanguages({ recordable: ['rust'] })).toEqual(['rust'])
    expect(recordableLanguages({ recordable: ['node', 'python'] })).toEqual(['python', 'node'])
    expect(recordableLanguages({ language: 'typescript', recordable: [] })).toEqual([])
    expect(recordableLanguages({ language: 'typescript' })).toEqual([])
    expect(recordableLanguages({ language: 'mixed' })).toEqual(['python'])
    expect(recordableLanguages(undefined)).toEqual(['python'])
  })

  it('a TypeScript map with recordable ["node"] has the button; with an empty list it has none', () => {
    openMap(tsMap, { language: 'typescript', recordable: ['node'] })
    expect(screen.getByRole('button', { name: 'Record a run' })).toBeInTheDocument()
    act(() => useImportStore.getState().remember(view(tsMap, { language: 'typescript', recordable: [] })))
    expect(screen.queryByRole('button', { name: 'Record a run' })).not.toBeInTheDocument()
  })
})

describe('the Node dialog', () => {
  it('has the command field with a node example and hint; no language choice; Start waits for the box', () => {
    const box = openDialog(tsMap, { language: 'typescript', recordable: ['node'] })
    expect(within(box).queryByRole('group', { name: 'Language' })).not.toBeInTheDocument()
    const command = within(box).getByRole('textbox', { name: 'Command' })
    expect(command).toHaveAttribute('placeholder', 'node src/cli.ts')
    expect(box).toHaveTextContent(NODE_HINT)
    expect(NODE_HINT).toBe('Start it with node directly. Needs Node 22.15 or newer.')
    expect(within(box).getByRole('spinbutton', { name: /^Time limit/ })).toHaveValue(60)
    expect(within(box).getByRole('checkbox', { name: 'Store short previews of values' })).not.toBeChecked()
    expect(within(box).getByRole('textbox', { name: 'Environment variables to pass' })).toBeInTheDocument()
    expect(within(box).queryByRole('textbox', { name: 'Program arguments' })).not.toBeInTheDocument()
    expect(box.querySelector('p.warning')).toHaveTextContent(RUN_WARNING)
    expect(box).not.toHaveTextContent(BUILD_WARNING)
    fireEvent.change(command, { target: { value: 'node src/cli.ts hi' } })
    const start = within(box).getByRole('button', { name: 'Start' })
    expect(start).toBeDisabled()
    fireEvent.click(trust(box))
    expect(start).toBeEnabled()
    expect(posts()).toEqual([])
  })

  it('sends the Node body with language "node" and remembers the command for Node only', async () => {
    const box = openDialog(tsMap, { language: 'typescript', recordable: ['node'] })
    fireEvent.change(within(box).getByRole('textbox', { name: 'Command' }), { target: { value: 'node ../support_bot_ts_offline/offline.mjs hi' } })
    fireEvent.change(within(box).getByRole('textbox', { name: 'Environment variables to pass' }), { target: { value: 'ORDER_API' } })
    fireEvent.click(trust(box))
    fireEvent.click(within(box).getByRole('button', { name: 'Start' }))
    await waitFor(() => expect(within(dialog()).getByRole('status')).toHaveTextContent(/Recording… \d+ s/))
    expect(posts()).toEqual([
      { method: 'POST', url: BASE, body: { command: 'node ../support_bot_ts_offline/offline.mjs hi', confirm_runs_code: true, timeout_s: 60, previews: false, env_names: ['ORDER_API'], language: 'node' } },
    ])
    expect(localStorage.getItem('pipelens.recording.command.imp_test.node')).toBe('node ../support_bot_ts_offline/offline.mjs hi')
    expect(localStorage.getItem('pipelens.recording.command.imp_test')).toBeNull()
  })

  it.each([
    [422, 'Recording needs Node 22.15 or newer; node is v20.19.2. Install a newer Node or set PIPELENS_NODE_BIN.'],
    [422, 'pipelens cannot record through tsx. Start it with node directly, for example: node src/cli.ts'],
    [422, 'Node was not found (node). Install Node 22.15 or newer, or set PIPELENS_NODE_BIN.'],
    [422, 'This map has no Python, TypeScript/JavaScript or Rust code to record.'],
  ])('shows the backend refusal %s "%s" inline and keeps the dialog open', async (status, detail) => {
    startAnswer = { status, body: { detail } }
    const box = openDialog(tsMap, { language: 'typescript', recordable: ['node'] })
    fireEvent.change(within(box).getByRole('textbox', { name: 'Command' }), { target: { value: 'npx tsx src/cli.ts' } })
    fireEvent.click(trust(box))
    fireEvent.click(within(box).getByRole('button', { name: 'Start' }))
    expect(await within(dialog()).findByRole('alert')).toHaveTextContent(detail)
    expect(within(dialog()).getByRole('button', { name: 'Start' })).toBeInTheDocument()
    expect(within(dialog()).getByRole('textbox', { name: 'Command' })).toHaveValue('npx tsx src/cli.ts')
  })
})

describe('the Rust dialog', () => {
  it('has program arguments, cargo arguments, the build limit, the network box off and the build warning', () => {
    const box = openDialog(rsMap, { language: 'rust', recordable: ['rust'] })
    expect(within(box).queryByRole('textbox', { name: 'Command' })).not.toBeInTheDocument()
    expect(within(box).getByRole('textbox', { name: 'Program arguments' })).toHaveValue('')
    expect(within(box).queryByRole('combobox', { name: 'Binary' })).not.toBeInTheDocument()
    expect(within(box).getByRole('textbox', { name: 'Extra cargo build arguments (optional)' })).toHaveValue('')
    expect(within(box).getByRole('spinbutton', { name: 'Build time limit (seconds)' })).toHaveValue(300)
    expect(within(box).getByRole('spinbutton', { name: 'Time limit (seconds)' })).toHaveValue(60)
    expect(within(box).getByRole('checkbox', { name: 'Let cargo download dependencies' })).not.toBeChecked()
    // Rust recordings have no value previews.
    expect(within(box).queryByRole('checkbox', { name: 'Store short previews of values' })).not.toBeInTheDocument()
    expect(within(box).getByRole('textbox', { name: 'Environment variables to pass' })).toBeInTheDocument()
    expect(box.querySelector('p.warning')).toHaveTextContent(`${RUN_WARNING} ${BUILD_WARNING}`)
    expect(BUILD_WARNING).toBe('Recording builds the project first. Building runs its build scripts and macros.')
    // No arguments is a valid run; the box is still needed.
    const start = within(box).getByRole('button', { name: 'Start' })
    expect(start).toBeDisabled()
    fireEvent.click(trust(box))
    expect(start).toBeEnabled()
  })

  it('sends the Rust body; no bin, previews off, network off by default', async () => {
    const box = openDialog(rsMap, { language: 'rust', recordable: ['rust'] })
    fireEvent.click(trust(box))
    fireEvent.click(within(box).getByRole('button', { name: 'Start' }))
    await waitFor(() => expect(posts()).toHaveLength(1))
    expect(posts()[0].body).toEqual({ command: '', confirm_runs_code: true, timeout_s: 60, previews: false, env_names: [], language: 'rust', build_args: [], build_time_limit_s: 300, allow_network: false })
  })

  it('asks for the binary once the backend says there are several, and sends it with the rest', async () => {
    startAnswer = { status: 422, body: { detail: "The package has several programs (support_bot, admin). Choose one with 'bin'." } }
    const box = openDialog(rsMap, { language: 'rust', recordable: ['rust'] })
    expect(within(box).queryByRole('combobox', { name: 'Binary' })).not.toBeInTheDocument()
    fireEvent.change(within(box).getByRole('textbox', { name: 'Program arguments' }), { target: { value: 'Where is my order 1234?' } })
    fireEvent.change(within(box).getByRole('textbox', { name: /Extra cargo build arguments/ }), { target: { value: ' --features  cli ' } })
    fireEvent.change(within(box).getByRole('spinbutton', { name: 'Build time limit (seconds)' }), { target: { value: '120' } })
    fireEvent.click(within(box).getByRole('checkbox', { name: 'Let cargo download dependencies' }))
    fireEvent.click(trust(box))
    fireEvent.click(within(box).getByRole('button', { name: 'Start' }))
    expect(await within(dialog()).findByRole('alert')).toHaveTextContent('The package has several programs (support_bot, admin).')
    const binary = within(dialog()).getByRole('combobox', { name: 'Binary' })
    expect([...binary.querySelectorAll('option')].map((o) => o.textContent)).toEqual(['Choose…', 'support_bot', 'admin'])
    expect(within(dialog()).getByRole('button', { name: 'Start' })).toBeDisabled()
    fireEvent.change(binary, { target: { value: 'admin' } })
    startAnswer = null
    fireEvent.click(within(dialog()).getByRole('button', { name: 'Start' }))
    await waitFor(() => expect(posts()).toHaveLength(2))
    expect(posts()[1].body).toEqual({
      command: 'Where is my order 1234?', confirm_runs_code: true, timeout_s: 60, previews: false, env_names: [],
      language: 'rust', build_args: ['--features', 'cli'], build_time_limit_s: 120, allow_network: true, bin: 'admin',
    })
  })

  it('fills the build fields from the last Rust recording, but not the network box or the trust box', async () => {
    recordings = [recording({ language: 'rust', command: 'hi', build: { args: ['--features', 'cli'], time_limit_s: 600, allow_network: true, bin: 'admin', duration_ms: 900 } })]
    openMap(rsMap, { language: 'rust', recordable: ['rust'] })
    fireEvent.click(screen.getByRole('button', { name: 'Walkthrough' })) // loads the list
    await waitFor(() => expect(requests.some((r) => r.url === BASE)).toBe(true))
    await waitFor(() => expect(useRecordingStoreList()).toHaveLength(1))
    fireEvent.click(screen.getByRole('button', { name: 'Record a run' }))
    const box = dialog()
    expect(within(box).getByRole('textbox', { name: /Extra cargo build arguments/ })).toHaveValue('--features cli')
    expect(within(box).getByRole('spinbutton', { name: 'Build time limit (seconds)' })).toHaveValue(600)
    expect(within(box).getByRole('textbox', { name: 'Binary' })).toHaveValue('admin')
    expect(within(box).getByRole('checkbox', { name: 'Let cargo download dependencies' })).not.toBeChecked()
    expect(trust(box)).not.toBeChecked()
  })

  it('refuses a build time limit out of range before sending anything', () => {
    const box = openDialog(rsMap, { language: 'rust', recordable: ['rust'] })
    fireEvent.change(within(box).getByRole('spinbutton', { name: 'Build time limit (seconds)' }), { target: { value: '1801' } })
    fireEvent.click(trust(box))
    fireEvent.submit(within(box).getByRole('button', { name: 'Start' }).closest('form')!)
    expect(within(box).getByRole('alert')).toHaveTextContent('The build time limit is a whole number of seconds from 5 to 1800.')
    expect(posts()).toEqual([])
  })

  it('shows "Building… N s" with Stop, then "Recording… N s", then the end', async () => {
    states = [{ status: 'building' }, { status: 'running' }, { status: 'running' }, { status: 'finished', duration_ms: 800, event_count: 30, exit_code: 0, warnings: ['2 const fn are not recorded.'] }]
    startAnswer = null
    const box = openDialog(rsMap, { language: 'rust', recordable: ['rust'] })
    fireEvent.click(trust(box))
    fireEvent.click(within(box).getByRole('button', { name: 'Start' }))
    await waitFor(() => expect(within(dialog()).getByRole('status')).toHaveTextContent(/^Building… \d+ s$/))
    expect(within(dialog()).getByRole('button', { name: 'Stop' })).toBeEnabled()
    expect(screen.getAllByRole('button', { name: 'Building…' }).length).toBeGreaterThan(0)
    await waitFor(() => expect(within(dialog()).getByRole('status')).toHaveTextContent(/^Recording… \d+ s$/), { timeout: 4000 })
    await waitFor(() => expect(within(dialog()).getByRole('status')).toHaveTextContent('Finished after 0.8 s, exit code 0. 30 events kept.'), { timeout: 5000 })
    expect(within(dialog()).getByRole('button', { name: 'Play it' })).toBeEnabled()
    expect(within(dialog()).getByRole('list', { name: 'Warnings' })).toHaveTextContent('2 const fn are not recorded.')
  }, 15000)

  it('Stop works while building', async () => {
    states = [{ status: 'building' }]
    const box = openDialog(rsMap, { language: 'rust', recordable: ['rust'] })
    fireEvent.click(trust(box))
    fireEvent.click(within(box).getByRole('button', { name: 'Start' }))
    fireEvent.click(await within(dialog()).findByRole('button', { name: 'Stop' }))
    await waitFor(() => expect(within(dialog()).getByRole('status')).toHaveTextContent('Stopped after 1.0 s.'))
    expect(posts().map((r) => r.url)).toEqual([BASE, `${BASE}/rec_new000000001/stop`])
  })

  it('a failed build shows "Build failed" and the build log, and no Play button', async () => {
    states = [{ status: 'build_failed', duration_ms: 4200, event_count: 0, exit_code: 101, build_log_tail: 'error[E0425]: cannot find value `x` in this scope\n --> src/main.rs:3:5', stderr_tail: null, note: 'The build failed.' }]
    const box = openDialog(rsMap, { language: 'rust', recordable: ['rust'] })
    fireEvent.click(trust(box))
    fireEvent.click(within(box).getByRole('button', { name: 'Start' }))
    await waitFor(() => expect(within(dialog()).getByRole('status')).toHaveTextContent('Build failed after 4.2 s.'), { timeout: 3000 })
    expect(within(dialog()).getByRole('status')).toHaveClass('warning')
    const log = within(dialog()).getByLabelText('Build output')
    expect(log).toHaveTextContent('error[E0425]: cannot find value')
    expect(log).toHaveClass('recording-stderr')
    expect(within(dialog()).queryByRole('button', { name: 'Play it' })).not.toBeInTheDocument()
    expect(within(dialog()).getByRole('button', { name: 'Record again' })).toBeInTheDocument()
    // Record again: a fresh form, the box empty again.
    fireEvent.click(within(dialog()).getByRole('button', { name: 'Record again' }))
    expect(trust(dialog())).not.toBeChecked()
  })

  it('shows refusals such as a missing cargo inline', async () => {
    startAnswer = { status: 422, body: { detail: 'cargo was not found. Install Rust (https://rustup.rs) or set PIPELENS_CARGO_BIN.' } }
    const box = openDialog(rsMap, { language: 'rust', recordable: ['rust'] })
    fireEvent.click(trust(box))
    fireEvent.click(within(box).getByRole('button', { name: 'Start' }))
    expect(await within(dialog()).findByRole('alert')).toHaveTextContent('cargo was not found. Install Rust (https://rustup.rs) or set PIPELENS_CARGO_BIN.')
    expect(dialog()).toBeInTheDocument()
  })
})

describe('a map with several recordable languages', () => {
  it('asks the language first; each choice shows its own fields and an empty trust box', () => {
    const box = openDialog(tsMap, { language: 'mixed', recordable: ['python', 'node', 'rust'] })
    const choice = within(box).getByRole('group', { name: 'Language' })
    const radios = within(choice).getAllByRole('radio')
    expect(radios.map((r) => r.closest('label')!.textContent!.trim())).toEqual(['Python', 'Node (TypeScript, JavaScript)', 'Rust'])
    expect(within(choice).getByRole('radio', { name: 'Python' })).toBeChecked()
    expect(within(box).getByRole('textbox', { name: 'Command' })).toHaveAttribute('placeholder', 'python app.py')
    fireEvent.click(trust(box))
    fireEvent.click(within(choice).getByRole('radio', { name: 'Rust' }))
    expect(within(box).getByRole('textbox', { name: 'Program arguments' })).toBeInTheDocument()
    expect(trust(box)).not.toBeChecked()
    fireEvent.click(within(choice).getByRole('radio', { name: 'Node (TypeScript, JavaScript)' }))
    expect(within(box).getByRole('textbox', { name: 'Command' })).toHaveAttribute('placeholder', 'node src/cli.ts')
    expect(trust(box)).not.toBeChecked()
  })

  it('sends the chosen language, Python too', async () => {
    localStorage.setItem('pipelens.recording.command.imp_test', 'python app.py')
    const box = openDialog(tsMap, { language: 'mixed', recordable: ['python', 'node'] })
    expect(within(box).getByRole('textbox', { name: 'Command' })).toHaveValue('python app.py')
    fireEvent.click(trust(box))
    fireEvent.click(within(box).getByRole('button', { name: 'Start' }))
    await waitFor(() => expect(posts()).toHaveLength(1))
    expect(posts()[0].body).toEqual({ command: 'python app.py', confirm_runs_code: true, timeout_s: 60, previews: false, env_names: [], language: 'python' })
  })
})

describe('the recordings list', () => {
  const open = async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Walkthrough' }))
    fireEvent.click(within(bar()).getByRole('button', { name: /^Show:/ }))
    const list = within(bar()).getByRole('list', { name: 'What to show' })
    await waitFor(() => expect(within(list).getAllByRole('listitem').length).toBeGreaterThan(1))
    return list
  }

  it('names the language of each row when the map has more than one; building and failed builds cannot be played', async () => {
    recordings = [
      recording({ id: 'rec_000000000003', language: 'rust', command: 'Where is my order 1234?', status: 'building', event_count: 0, exit_code: null, duration_ms: null }),
      recording({ id: 'rec_000000000002', language: 'rust', command: 'hello', status: 'build_failed', event_count: 0 }),
      recording({ id: 'rec_000000000001', language: 'node', command: 'node src/cli.ts hi' }),
      recording({ id: 'rec_000000000000', language: 'typescript', command: 'node old.js', started_at: '2026-12-09T09:00:00Z' }),
    ]
    openMap(tsMap, { language: 'mixed', recordable: ['node', 'rust'] })
    const list = await open()
    const rows = within(list).getAllByRole('button', { name: (name) => !name.startsWith('Delete') && name.includes(' · ') })
    expect(rows.map((b) => b.textContent!.replace(/^.*? · /, ''))).toEqual(['Rust · Where is my order 1234? · building', 'Rust · hello · build failed', 'Node · node src/cli.ts hi · finished', 'TypeScript · node old.js · finished'])
    expect(rows.map((b) => (b as HTMLButtonElement).disabled)).toEqual([true, true, false, false])
    expect(within(list).getByRole('button', { name: /^Delete .*building$/ })).toBeDisabled()
    expect(within(list).getByRole('button', { name: /^Delete .*build failed$/ })).toBeEnabled()
  })

  it('leaves the language out with one recordable language', async () => {
    recordings = [recording({})]
    openMap(tsMap, { language: 'typescript', recordable: ['node'] })
    const list = await open()
    expect(list).toHaveTextContent('node src/cli.ts Where is my order 1234? · finished')
    expect(list).not.toHaveTextContent('Node ·')
  })

  it('reads the programs out of the several-programs refusal, and nothing out of other texts', () => {
    expect(binsFromRefusal("The package has several programs (a, b-c). Choose one with 'bin'.")).toEqual(['a', 'b-c'])
    expect(binsFromRefusal("The package has no program called 'x'. It has: a, b.")).toBeNull()
    expect(binsFromRefusal(null)).toBeNull()
  })

  it('statusLine and describeRecording know the build statuses', () => {
    expect(statusLine(recording({ status: 'building' }))).toBe('Building…')
    expect(statusLine(recording({ status: 'build_failed', duration_ms: 1500 }))).toBe('Build failed after 1.5 s.')
    expect(describeRecording(recording({ language: 'rust', command: 'x', status: 'build_failed' }), true)).toMatch(/ · Rust · x · build failed$/)
  })
})

// ---- Replay and overlay on the TS and Rust maps (hand-written recordings) ----

type Hop = [kind: 'enter' | 'return', fn: string, node: string, from: string | null, edge: string | null, depth: number, thread?: number]

function makeTour(prefix: string, hops: Hop[]): RecordedTour {
  const stops: RecordedStop[] = hops.map(([kind, fn, node, from, edge, depth], i) => ({
    n: i + 1, kind, function: `fn:${prefix}:${fn}`, node_id: node, from_node_id: from, edge_id: edge, backwards: kind === 'return',
    file: fn.split(':')[0], line: 1, depth, confidence: 'exact', option: null, seen_at: null,
    text: kind === 'enter' ? `Called \`${fn.split(':')[1]}\`.` : `Back in \`${fn.split(':')[1]}\`.`, duration_us: 100, repeats: 1, preview: null,
  }))
  // Node and Rust tours say on the stop when it ran off the main thread.
  hops.forEach(([, , , , , , thread], i) => {
    if (thread) stops[i].text = `${stops[i].text.slice(0, -1)} (on thread ${thread}).`
  })
  return { import_id: 'imp_test', recording_id: 'rec_000000000001', start: stops[0].function, source: 'trace', stops, cut: null }
}

function tsTour() {
  return makeTour('ts', [
    ['enter', 'src/cli.ts:main', 's_4', null, null, 0],
    ['enter', 'src/bot.ts:handleTicket', 's_1', 's_4', 'c_4', 1],
    ['enter', 'src/classify.ts:classifyTicket', 's_2', 's_1', 'c_1', 2],
    ['enter', 'src/classify.ts:normalise', 's_3', 's_2', 'c_3', 3],
    ['return', 'src/classify.ts:classifyTicket', 's_2', 's_3', 'c_3', 2],
    ['return', 'src/bot.ts:handleTicket', 's_1', 's_2', 'c_1', 1],
    ['enter', 'src/router.ts:route', 's_12', 's_1', 'c_2', 2],
    ['enter', 'src/handlers.ts:handleShipping', 's_6', 's_12', 'c_13', 3],
    ['enter', 'src/orderId.cjs:findOrderId', 's_11', 's_6', 'c_6', 4],
    ['return', 'src/handlers.ts:handleShipping', 's_6', 's_11', 'c_6', 3],
    ['enter', 'src/tools.ts:fetchOrderStatus', 's_14', 's_6', 'c_7', 4, 1],
  ])
}

function tsOverlay(): Overlay {
  return {
    recording_id: 'rec_000000000001',
    used_edges: { c_4: 1, c_1: 1, c_3: 1, c_2: 1, c_13: 1, c_6: 1, c_7: 1, c_8: 1, c_10: 1, c_11: 3 },
    unused_edges: ['c_5', 'c_9', 'c_12', 'c_14', 'c_15'],
    used_nodes: ['s_4', 's_1', 's_2', 's_3', 's_12', 's_6', 's_11', 's_14', 's_8', 's_9', 's_10'],
    missed: [
      { caller: 'fn:ts:src/handlers.ts:handleShipping', caller_name: 'handleShipping', callee: 'fn:ts:src/lib/retrieve.ts:search', callee_name: 'search', file: 'src/lib/retrieve.ts', line: 5, count: 2, from_node_id: 's_6', to_node_id: 's_9', reason: 'no_arrow' },
      { caller: null, caller_name: '(arrow)', callee: 'fn:ts:src/lib/answer.ts:trim', callee_name: 'trim', file: 'src/lib/answer.ts', line: 30, count: 1, from_node_id: null, to_node_id: null, reason: 'not_on_map' },
    ],
  }
}

function rsTour() {
  return makeTour('rs', [
    ['enter', 'src/main.rs:main', 's_14', null, null, 0],
    ['enter', 'src/bot.rs:Bot::new', 's_1', 's_14', 'c_16', 1],
    ['return', 'src/main.rs:main', 's_14', 's_1', 'c_16', 0],
    ['enter', 'src/bot.rs:Bot::handle_ticket', 's_2', 's_14', 'c_17', 1],
    ['enter', 'src/llm/classify.rs:classify_ticket', 's_13', 's_2', 'c_1', 2],
    ['enter', 'src/llm/classify.rs:Category::from_reply', 's_12', 's_13', 'c_15', 3],
    ['return', 'src/bot.rs:Bot::handle_ticket', 's_2', 's_12', null, 1],
    ['enter', 'src/handlers/mod.rs:route', 's_7', 's_2', 'c_3', 2],
    ['enter', 'src/handlers/mod.rs:run', 's_8', 's_7', 'c_6', 3],
    ['enter', 'src/handlers/shipping.rs:Shipping::handle', 's_10', 's_8', 'c_8', 4, 2],
  ])
}

function rsOverlay(): Overlay {
  return {
    recording_id: 'rec_000000000001',
    used_edges: { c_16: 1, c_17: 1, c_1: 1, c_15: 1, c_2: 1, c_3: 1, c_6: 1, c_8: 1, c_11: 1, c_12: 1, c_13: 1, c_14: 1, c_4: 4 },
    unused_edges: ['c_5', 'c_7', 'c_9', 'c_10'],
    used_nodes: ['s_14', 's_1', 's_2', 's_13', 's_12', 's_3', 's_7', 's_8', 's_10', 's_15', 's_16', 's_11', 's_4', 's_5'],
    missed: [
      { caller: 'fn:rs:src/bot.rs:Bot::log', caller_name: 'Bot::log', callee: null, callee_name: 'Category::label', file: 'src/llm/classify.rs', line: 20, count: 1, from_node_id: null, to_node_id: null, reason: 'not_on_map' },
      { caller: 'fn:rs:src/bot.rs:Bot::log', caller_name: 'Bot::log', callee: 'fn:rs:src/llm/classify.rs:Category::from_reply', callee_name: 'Category::from_reply', file: 'src/llm/classify.rs', line: 9, count: 1, from_node_id: 's_3', to_node_id: 's_12', reason: 'no_arrow' },
    ],
  }
}

describe.each([
  ['TypeScript', tsMap, 'node', tsTour, tsOverlay, 's_14', 'handleShipping → search (2 times): no arrow on the map src/lib/retrieve.ts:5'],
  ['Rust', rsMap, 'rust', rsTour, rsOverlay, 's_10', 'Bot::log → Category::label: not_on_map'.replace('not_on_map', 'not on the map src/llm/classify.rs:20')],
] as const)('replaying a %s recording', (_name, map, language, makeT, makeO, lastNode, firstMissed) => {
  async function playSaved() {
    tour = makeT()
    overlay = makeO()
    recordings = [recording({ language })]
    openMap(map, { language: language === 'rust' ? 'rust' : 'typescript', recordable: [language] })
    fireEvent.click(screen.getByRole('button', { name: 'Walkthrough' }))
    fireEvent.click(within(bar()).getByRole('button', { name: /^Show:/ }))
    const list = within(bar()).getByRole('list', { name: 'What to show' })
    fireEvent.click(await within(list).findByRole('button', { name: (name) => !name.startsWith('Delete') && name.endsWith('· finished') }))
    await waitFor(() => expect(player().tour).not.toBeNull())
  }

  it('plays on the map boxes, labelled "Recorded run", with the recording note', async () => {
    await playSaved()
    expect(within(bar()).getByText('Recorded run')).toHaveClass('tour-source-trace')
    expect(panel()).toHaveTextContent(RECORDED_NOTE)
    const boxes = new Set(map.nodes.map((n) => n.id))
    for (const stop of tour.stops) {
      expect(boxes).toContain(stop.node_id)
      if (stop.edge_id) expect(map.edges!.find((e) => e.id === stop.edge_id)).toMatchObject({ kind: 'calls' })
    }
    expect(screen.getByTestId(`node-${tour.stops[0].node_id}`)).toHaveClass('node-tour-active')
    act(() => player().jump(tour.stops.length))
    expect(screen.getByTestId(`node-${lastNode}`)).toHaveClass('node-tour-active')
    expect(screen.getByTestId(`node-${tour.stops[0].node_id}`)).toHaveClass('node-tour-visited')
  })

  it('marks a stop that ran off the main thread', async () => {
    await playSaved()
    act(() => player().jump(tour.stops.length))
    expect(panel().querySelector('.tour-badges')).toHaveTextContent('other thread')
    act(() => player().jump(1))
    expect(panel().querySelector('.tour-badges')).not.toHaveTextContent('other thread')
    expect(badges(tour.stops[0])).toEqual([])
  })

  it('lists the calls the map missed', async () => {
    await playSaved()
    const missed = within(panel()).getByRole('region', { name: 'Calls the map missed' })
    expect(within(missed).getAllByRole('listitem').map((li) => li.textContent)).toContain(firstMissed)
  })

  it('marks used, unused and missed arrows with counts, also in the group view', () => {
    const o = makeO()
    flow().load(map, true)
    const edges = styleEdges(flow().edges, [], undefined, undefined, o)
    for (const [id, count] of Object.entries(o.used_edges)) {
      const edge = edges.find((e) => e.id === id)!
      expect(edge.className).toContain('edge-rec-used')
      expect(edge.label).toBe(`${count}×`)
    }
    for (const id of o.unused_edges) expect(edges.find((e) => e.id === id)!.className).toContain('edge-rec-unused')
    const drawn = o.missed.filter((m) => m.from_node_id && m.to_node_id)
    expect(edges.filter((e) => isMissedEdge(e.id))).toEqual(drawn.map((m) => expect.objectContaining({ source: m.from_node_id, target: m.to_node_id, className: 'edge-calls edge-rec-missed', label: `${m.count}×` })))

    // Group view: every box but the handlers on its own; the three handlers in one group.
    const handlers = language === 'rust' ? ['s_6', 's_9', 's_10'] : ['s_5', 's_6', 's_7']
    const owner = (id: string) => (handlers.includes(id) ? 'group:handlers' : id)
    const grouped = groupEdges(edges, owner, undefined, o)
    const into = grouped.find((e) => e.target === 'group:handlers' && e.source === (language === 'rust' ? 's_8' : 's_12'))!
    expect(into.className).toContain('edge-rec-used')
    expect(into.label).toBe('3 calls · 1×')
    expect(flow().dirty).toBe(false)
  })
})
