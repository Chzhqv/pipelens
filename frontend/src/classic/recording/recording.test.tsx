// Recording a run and replaying it (plan "walkthrough stage 2", R2), with a fake backend.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { styleEdges } from '../canvas/edgeStyle'
import type { Flow } from '../../shared/api/types.gen'
import { useImportStore } from '../importer/importStore'
import { useFlowStore } from '../store/flowStore'
import realMap from '../tour/fixtures/support_bot.map.json'
import realStarts from '../tour/fixtures/support_bot.starts.json'
import { FIXED_NOTE, formatDuration, noteFor, placeAt, RECORDED_NOTE, sourceLabel, stopFacts, stopPreview } from '../tour/player'
import { useTourStore } from '../tour/tourStore'
import type { TourStart } from '../tour/types'
import api from './fixtures/support_bot.api.json'
import handOverlay from './fixtures/hand_written.overlay.json'
import { isMissedEdge } from './overlay'
import { RUN_WARNING } from './RecordDialog'
import { resetRecordings, useRecordingStore } from './recordingStore'
import type { Overlay, RecordedTour, Recording } from './types'

const map = realMap as Flow
const starts = realStarts as TourStart[]
// The backend's hand-written recording (an unmapped helper, an error, repeats 12, another thread),
// its tour snapshot, and the overlay the backend builds for it on the same map
// (backend/tests/recording/test_to_tour.py; written with pipelens.recording.overlay.build_overlay).
const backendFile = (name: string) => JSON.parse(readFileSync(resolve(import.meta.dirname, `../../../../backend/tests/recording/${name}`), 'utf8'))
const saved = { ...backendFile('hand_written.recording.json'), events: [] } as Recording
const recordedTour = backendFile('hand_written.tour.json') as RecordedTour
const overlay = handOverlay as Overlay
const pipeline: Flow = { ...map, id: 'flow_made', nodes: [], edges: [], meta: { mode: 'pipeline', origin: 'import', import_id: 'imp_test' } }
const BASE = '/api/imports/imp_test/recordings'

let requests: { method: string; url: string; body?: unknown }[]
let recordings: Recording[]
/** What GET of a running recording answers next. */
let nextStatus: Recording['status']
let startAnswer: { status: number; body?: unknown } | null

function fakeBackend() {
  const answer = (body: unknown, status = 200) => new Response(body === undefined ? null : JSON.stringify(body), { status })
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    requests.push({ method, url, body: init?.body ? JSON.parse(String(init.body)) : undefined })
    if (url === '/api/health') return answer({ status: 'ok' })
    if (url === '/api/imports/imp_test/tour/starts') return answer(starts)
    if (url === '/api/imports/imp_test') return answer({ id: 'imp_test', status: 'done', source: '/x/support_bot', warnings: [], no_entry_points: false, flow: map, error: null })
    if (url.startsWith('/api/imports/imp_test/source')) {
      const params = new URL(url, 'http://x').searchParams
      const start = Number(params.get('start'))
      const end = Number(params.get('end'))
      return answer({ file: params.get('file'), start, end, lines: Array.from({ length: end - start + 1 }, (_, i) => `line ${start + i}`) })
    }
    if (url === BASE && method === 'GET') return answer(recordings)
    if (url === BASE && method === 'POST') {
      if (startAnswer) return answer(startAnswer.body, startAnswer.status)
      const body = JSON.parse(String(init!.body))
      const running: Recording = { ...saved, id: 'rec_new000000001', command: body.command, previews: body.previews, env_names: body.env_names, status: 'running', exit_code: null, duration_ms: null, event_count: 0, note: null, started_at: '2026-12-10T09:00:00Z' }
      recordings = [running, ...recordings]
      return answer(running, 201)
    }
    const one = url.match(/^\/api\/imports\/imp_test\/recordings\/(\w+)(\/\w+)?(\?.*)?$/)
    if (one) {
      const [, id, tail] = one
      const index = recordings.findIndex((r) => r.id === id)
      if (index < 0) return answer({ detail: 'not found' }, 404)
      if (tail === '/tour') return answer({ ...recordedTour, recording_id: id })
      if (tail === '/overlay') return answer({ ...overlay, recording_id: id })
      if (tail === '/stop') {
        recordings[index] = { ...recordings[index], status: 'stopped', duration_ms: 2500, event_count: 24, note: 'Stopped by you; kept 24 events.' }
        return answer(recordings[index])
      }
      if (method === 'DELETE') {
        recordings.splice(index, 1)
        return answer(undefined, 204)
      }
      if (recordings[index].status === 'running' && nextStatus !== 'running') {
        recordings[index] = {
          ...recordings[index],
          status: nextStatus,
          exit_code: nextStatus === 'failed' ? 1 : 0,
          duration_ms: 1234,
          event_count: nextStatus === 'failed' ? 3 : 24,
          note: nextStatus === 'failed' ? 'The command ended with exit code 1.' : 'Finished; kept 24 events.',
          stderr_tail: nextStatus === 'failed' ? 'Traceback (most recent call last):\nModuleNotFoundError: No module named openai' : null,
        }
      }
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
const writes = () => requests.filter((r) => r.method !== 'GET')

function openMap() {
  render(<App />)
  act(() => flow().load(map, true))
}

function openDialog() {
  openMap()
  fireEvent.click(screen.getByRole('button', { name: 'Record a run' }))
  return dialog()
}

/** Open the walkthrough bar and choose the saved recording from the source picker. */
async function playSaved() {
  openMap()
  fireEvent.click(screen.getByRole('button', { name: 'Walkthrough' }))
  fireEvent.click(within(bar()).getByRole('button', { name: /^Show:/ }))
  const list = within(bar()).getByRole('list', { name: 'What to show' })
  const choice = await within(list).findByRole('button', { name: (name) => !name.startsWith('Delete') && name.endsWith('run.py Where is my order 1234? · finished') })
  fireEvent.click(choice)
  await waitFor(() => expect(player().tour).not.toBeNull())
}

beforeEach(() => {
  requests = []
  recordings = [saved]
  nextStatus = 'running'
  startAnswer = null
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

describe('the Record a run dialog', () => {
  it('is on maps next to Walkthrough, not on pipelines', () => {
    openMap()
    const buttons = [...document.querySelectorAll('.banner button')].map((b) => b.textContent)
    expect(buttons.indexOf('Record a run')).toBe(buttons.indexOf('Walkthrough') + 1)
    act(() => flow().load(pipeline, true))
    expect(screen.queryByRole('button', { name: 'Record a run' })).not.toBeInTheDocument()
  })

  it('is not offered for an import in another language', async () => {
    useImportStore.getState().remember({ id: 'imp_test', status: 'done', source: '/x/web', warnings: [], no_entry_points: false, flow: map, error: null, language: 'typescript' })
    openMap()
    expect(screen.queryByRole('button', { name: 'Record a run' })).not.toBeInTheDocument()
  })

  it('shows the warning; Start is disabled until it is ticked; previews are off', () => {
    localStorage.setItem('pipelens.recording.command.imp_test', 'python app.py')
    const box = openDialog()
    expect(box).toHaveTextContent(RUN_WARNING)
    expect(RUN_WARNING).toBe(
      "This runs the project's own code on your computer, with your user's rights and without a sandbox. It can read and change files and use the network. Only record projects you trust.",
    )
    expect(within(box).getByRole('textbox', { name: 'Command' })).toHaveValue('python app.py')
    expect(within(box).getByRole('spinbutton', { name: /Time limit/ })).toHaveValue(60)
    expect(within(box).getByRole('checkbox', { name: 'Store short previews of values' })).not.toBeChecked()
    const start = within(box).getByRole('button', { name: 'Start' })
    expect(start).toBeDisabled()
    fireEvent.click(within(box).getByRole('checkbox', { name: /I trust this project/ }))
    expect(start).toBeEnabled()
    fireEvent.change(within(box).getByRole('textbox', { name: 'Command' }), { target: { value: '  ' } })
    expect(start).toBeDisabled()
    expect(writes()).toEqual([])
  })

  it('starts, polls until the end, remembers the command and plays the recording', async () => {
    const box = openDialog()
    fireEvent.change(within(box).getByRole('textbox', { name: 'Command' }), { target: { value: 'python ../support_bot_offline/run.py Where is my order 1234?' } })
    fireEvent.change(within(box).getByRole('spinbutton', { name: /Time limit/ }), { target: { value: '30' } })
    fireEvent.click(within(box).getByRole('checkbox', { name: 'Store short previews of values' }))
    fireEvent.change(within(box).getByRole('textbox', { name: 'Environment variables to pass' }), { target: { value: 'OPENAI_API_KEY, ORDER_API' } })
    fireEvent.click(within(box).getByRole('checkbox', { name: /I trust this project/ }))
    fireEvent.click(within(box).getByRole('button', { name: 'Start' }))

    await waitFor(() => expect(within(dialog()).getByRole('status')).toHaveTextContent(/Recording… \d+ s/))
    expect(writes()).toEqual([
      {
        method: 'POST',
        url: BASE,
        body: { command: 'python ../support_bot_offline/run.py Where is my order 1234?', confirm_runs_code: true, timeout_s: 30, previews: true, env_names: ['OPENAI_API_KEY', 'ORDER_API'] },
      },
    ])
    expect(within(dialog()).getByRole('button', { name: 'Stop' })).toBeInTheDocument()
    expect(localStorage.getItem('pipelens.recording.command.imp_test')).toBe('python ../support_bot_offline/run.py Where is my order 1234?')

    // Still running at the first poll, finished at a later one.
    await waitFor(() => expect(requests.filter((r) => r.url === `${BASE}/rec_new000000001`).length).toBeGreaterThan(0), { timeout: 3000 })
    nextStatus = 'finished'
    await waitFor(() => expect(within(dialog()).getByRole('status')).toHaveTextContent('Finished after 1.2 s, exit code 0. 24 events kept.'), { timeout: 3000 })
    expect(dialog()).toHaveTextContent('Finished; kept 24 events.')
    expect(useRecordingStore.getState().list[0]).toMatchObject({ id: 'rec_new000000001', status: 'finished' })

    fireEvent.click(within(dialog()).getByRole('button', { name: 'Play it' }))
    expect(screen.queryByRole('dialog', { name: 'Record a run' })).not.toBeInTheDocument()
    await waitFor(() => expect(player().tour).not.toBeNull())
    expect(player().recordingId).toBe('rec_new000000001')
    expect(within(bar()).getByText('Recorded run')).toHaveClass('tour-source-trace')
    // Polling stopped once it ended.
    const polls = requests.length
    await new Promise((r) => setTimeout(r, 1200))
    expect(requests.filter((r) => r.url === `${BASE}/rec_new000000001`).length).toBe(requests.slice(0, polls).filter((r) => r.url === `${BASE}/rec_new000000001`).length)
  })

  it('Stop stops the recording and keeps what it had', async () => {
    const box = openDialog()
    fireEvent.change(within(box).getByRole('textbox', { name: 'Command' }), { target: { value: 'python slow.py' } })
    fireEvent.click(within(box).getByRole('checkbox', { name: /I trust this project/ }))
    fireEvent.click(within(box).getByRole('button', { name: 'Start' }))
    fireEvent.click(await within(dialog()).findByRole('button', { name: 'Stop' }))
    await waitFor(() => expect(within(dialog()).getByRole('status')).toHaveTextContent('Stopped after 2.5 s. 24 events kept.'))
    expect(writes().map((r) => `${r.method} ${r.url}`)).toEqual([`POST ${BASE}`, `POST ${BASE}/rec_new000000001/stop`])
    expect(within(dialog()).getByRole('button', { name: 'Play it' })).toBeEnabled()
  })

  it('a failed recording shows its note and the end of its error output', async () => {
    nextStatus = 'failed'
    const box = openDialog()
    fireEvent.change(within(box).getByRole('textbox', { name: 'Command' }), { target: { value: 'python main.py' } })
    fireEvent.click(within(box).getByRole('checkbox', { name: /I trust this project/ }))
    fireEvent.click(within(box).getByRole('button', { name: 'Start' }))
    await waitFor(() => expect(within(dialog()).getByRole('status')).toHaveTextContent('Failed after 1.2 s, exit code 1. 3 events kept.'), { timeout: 3000 })
    expect(dialog()).toHaveTextContent('The command ended with exit code 1.')
    expect(within(dialog()).getByLabelText('Error output')).toHaveTextContent('ModuleNotFoundError: No module named openai')
  })

  it('shows why the server refused to start', async () => {
    startAnswer = { status: 409, body: { detail: 'A recording of this import is already running.' } }
    const box = openDialog()
    fireEvent.change(within(box).getByRole('textbox', { name: 'Command' }), { target: { value: 'python main.py' } })
    fireEvent.click(within(box).getByRole('checkbox', { name: /I trust this project/ }))
    fireEvent.click(within(box).getByRole('button', { name: 'Start' }))
    expect(await within(dialog()).findByRole('alert')).toHaveTextContent('A recording of this import is already running.')
    expect(within(dialog()).getByRole('button', { name: 'Start' })).toBeInTheDocument()
  })

  it('refuses a bad variable name or time limit before sending anything', () => {
    const box = openDialog()
    fireEvent.change(within(box).getByRole('textbox', { name: 'Command' }), { target: { value: 'python main.py' } })
    fireEvent.click(within(box).getByRole('checkbox', { name: /I trust this project/ }))
    fireEvent.change(within(box).getByRole('textbox', { name: 'Environment variables to pass' }), { target: { value: 'OK KEY=secret' } })
    fireEvent.click(within(box).getByRole('button', { name: 'Start' }))
    expect(within(box).getByRole('alert')).toHaveTextContent('Not a variable name: KEY=secret')
    fireEvent.change(within(box).getByRole('textbox', { name: 'Environment variables to pass' }), { target: { value: '' } })
    fireEvent.change(within(box).getByRole('spinbutton', { name: /Time limit/ }), { target: { value: '601' } })
    // The browser's own check would stop this click; submit past it to test ours.
    fireEvent.submit(within(box).getByRole('button', { name: 'Start' }).closest('form')!)
    expect(within(box).getByRole('alert')).toHaveTextContent('from 5 to 600')
    expect(writes()).toEqual([])
  })
})

describe('the source picker', () => {
  it('lists Guess and the saved recordings; a guessed tour is labelled Guess', async () => {
    openMap()
    fireEvent.click(screen.getByRole('button', { name: 'Walkthrough' }))
    expect(within(bar()).getByText('Guess')).toHaveClass('tour-source-guess')
    expect(panel()).toHaveTextContent(FIXED_NOTE)
    fireEvent.click(within(bar()).getByRole('button', { name: /^Show:/ }))
    const list = within(bar()).getByRole('list', { name: 'What to show' })
    await waitFor(() => expect(within(list).getAllByRole('listitem')).toHaveLength(2))
    expect(within(list).getByRole('button', { name: 'Guess from reading the code' })).toHaveAttribute('aria-pressed', 'true')
    expect(list).toHaveTextContent('python ../support_bot_offline/run.py Where is my order 1234? · finished')
    expect(list).toHaveTextContent('2026')
  })

  it('choosing a recording loads its tour and overlay; Guess goes back', async () => {
    await playSaved()
    expect(requests.map((r) => r.url)).toEqual(expect.arrayContaining([`${BASE}/rec_0123456789ab/tour`, `${BASE}/rec_0123456789ab/overlay`]))
    expect(player().overlay).toEqual(overlay)
    expect(within(bar()).getByText('Recorded run')).toHaveClass('tour-source-trace')
    expect(within(bar()).queryByRole('combobox', { name: /Start at/ })).not.toBeInTheDocument()
    expect(bar()).toHaveTextContent('Shortened: 1 other thread is not shown.')
    expect(screen.getByTestId('node-s_5')).toHaveClass('node-tour-active')

    fireEvent.click(within(bar()).getByRole('button', { name: /^Show:/ }))
    fireEvent.click(within(bar()).getByRole('button', { name: 'Guess from reading the code' }))
    expect(player()).toMatchObject({ recordingId: null, overlay: null, tour: null })
    expect(within(bar()).getByText('Guess')).toBeInTheDocument()
    expect(within(bar()).getByRole('combobox', { name: /Start at/ })).toBeInTheDocument()
    expect(panel()).toHaveTextContent(FIXED_NOTE)
  })

  it('Delete asks once, then deletes; the shown recording goes back to the guess', async () => {
    await playSaved()
    fireEvent.click(within(bar()).getByRole('button', { name: /^Show:/ }))
    const list = within(bar()).getByRole('list', { name: 'What to show' })
    fireEvent.click(within(list).getByRole('button', { name: /^Delete .*finished$/ }))
    expect(writes()).toEqual([])
    fireEvent.click(within(list).getByRole('button', { name: 'Keep' }))
    expect(within(list).queryByRole('group', { name: 'Confirm delete' })).not.toBeInTheDocument()
    expect(writes()).toEqual([])

    fireEvent.click(within(list).getByRole('button', { name: /^Delete .*finished$/ }))
    fireEvent.click(within(list).getByRole('button', { name: 'Yes, delete' }))
    await waitFor(() => expect(writes()).toEqual([{ method: 'DELETE', url: `${BASE}/rec_0123456789ab`, body: undefined }]))
    await waitFor(() => expect(within(list).queryByRole('button', { name: /^(?!Delete).*finished$/ })).not.toBeInTheDocument())
    expect(player().recordingId).toBeNull()
    expect(player().overlay).toBeNull()
    expect(within(bar()).getByText('Guess')).toBeInTheDocument()
  })

  it('a reopened bar lists the recordings again', async () => {
    await playSaved()
    fireEvent.click(within(bar()).getByRole('button', { name: 'Close' }))
    fireEvent.click(screen.getByRole('button', { name: 'Walkthrough' }))
    fireEvent.click(within(bar()).getByRole('button', { name: /^Show:/ }))
    expect(await within(bar()).findByRole('button', { name: /^(?!Delete).*run\.py.*finished$/ })).toBeInTheDocument()
    expect(requests.filter((r) => r.url === BASE && r.method === 'GET').length).toBe(2)
  })
})

describe('replaying a recording', () => {
  it('shows the recording note, and duration and repeats only where the sentence does not say them', async () => {
    await playSaved()
    expect(panel()).toHaveTextContent(RECORDED_NOTE)
    expect(RECORDED_NOTE).toBe('This is a recording of one real run. Another run, with other input, can take another path.')
    expect(panel()).not.toHaveTextContent(FIXED_NOTE)
    expect(panel().querySelector('.tour-note')).toHaveClass('tour-note-trace')
    // "Start: `main`. Took 1.2 s." already says the duration.
    expect(panel()).toHaveTextContent('Start: main. Took 1.2 s.')
    expect(panel().querySelector('.tour-facts')).toBeNull()

    act(() => player().jump(5)) // Back in classify_ticket
    expect(panel().querySelector('.tour-facts')).toHaveTextContent('The call took 12 µs')

    act(() => player().jump(12))
    expect(panel()).toHaveTextContent('fetch_order_status raised HTTPError. Back in handle_shipping.')

    act(() => player().jump(13))
    expect(panel()).toHaveTextContent('handle_shipping called load_faq 12 times in a row. The first call took 120 µs.')
    expect(panel().querySelector('.tour-facts')).toBeNull()
    expect(within(panel()).getByRole('navigation', { name: 'Call stack' })).toHaveTextContent('main › handle_ticket › route › handle_shipping › load_faq')

    act(() => player().jump(14)) // Back in handle_shipping, after load_faq
    expect(panel().querySelector('.tour-facts')).toHaveTextContent('The call took 120 µs · 12 times in a row')
    expect(within(panel()).queryByLabelText('Preview of values')).not.toBeInTheDocument()
  })

  it('shows the preview on a stop when the recording has one', () => {
    render(<App />)
    act(() => flow().load(map, true))
    const stops = recordedTour.stops.map((s, i) => (i === 8 ? { ...s, preview: "text='Where is my order 1234?'" } : s))
    act(() => player().show({ ...recordedTour, stops }, overlay))
    act(() => player().jump(9))
    expect(within(panel()).getByLabelText('Preview of values')).toHaveTextContent("text='Where is my order 1234?'")
    act(() => player().jump(10))
    expect(within(panel()).queryByLabelText('Preview of values')).not.toBeInTheDocument()
  })

  it('lists every call the map missed', async () => {
    await playSaved()
    const missed = within(panel()).getByRole('region', { name: 'Calls the map missed' })
    const items = within(missed).getAllByRole('listitem').map((li) => li.textContent)
    expect(items).toEqual([
      'handle_shipping → _helper: not on the map support_bot/router.py:40',
      '_helper → find_order_id: not on the map support_bot/tools.py:10',
      'handle_shipping → load_faq (12 times): no arrow on the map support_bot/retrieve.py:9',
    ])
  })

  it('a hand-written recording plays in the Stage 1 player from start to end (D2.2)', async () => {
    await playSaved()
    expect(bar().querySelector('.tour-count')).toHaveTextContent(`1 / ${recordedTour.stops.length}`)
    vi.useFakeTimers()
    fireEvent.click(within(bar()).getByRole('button', { name: 'Play' }))
    act(() => vi.advanceTimersByTime(60_000))
    expect(player()).toMatchObject({ at: recordedTour.stops.length - 1, playing: false })
    expect(panel()).toHaveTextContent('Back in main.')
    expect(screen.getByTestId('node-s_5')).toHaveClass('node-tour-active')
    expect(screen.getByTestId('node-s_10')).toHaveClass('node-tour-visited')
  })

  it('plays at the Stage 1 timing', async () => {
    await playSaved()
    vi.useFakeTimers()
    act(() => player().play())
    act(() => vi.advanceTimersByTime(1199))
    expect(player().at).toBe(0)
    act(() => vi.advanceTimersByTime(1))
    expect(player().at).toBe(1)
  })

  it('closing removes the overlay; the map is unchanged and not dirty', async () => {
    await playSaved()
    expect(flow().dirty).toBe(false)
    fireEvent.click(within(bar()).getByRole('button', { name: 'Close' }))
    expect(player()).toMatchObject({ open: false, tour: null, overlay: null, recordingId: null })
    expect(screen.queryByRole('region', { name: 'Calls the map missed' })).not.toBeInTheDocument()
    expect(flow().toFlow()).toEqual(map)
    expect(flow().edges.some((e) => isMissedEdge(e.id))).toBe(false)
    expect(flow().dirty).toBe(false)
    expect(writes()).toEqual([])
  })
})

describe('the overlay on the map', () => {
  it('used arrows get a count, unused ones are faded, missed calls are extra dashed arrows', () => {
    flow().load(map, true)
    const edges = styleEdges(flow().edges, [], undefined, undefined, overlay)
    const byId = Object.fromEntries(edges.map((e) => [e.id, e]))
    expect(byId.c_4).toMatchObject({ className: 'edge-calls edge-rec-used', label: '1×' })
    expect(byId.c_9).toMatchObject({ className: 'edge-calls edge-uncertain edge-rec-used', label: '1×' })
    for (const id of ['c_1', 'c_6', 'c_7', 'c_8', 'c_10', 'c_11', 'c_13', 'c_14']) {
      expect(byId[id].className).toBe(`edge-calls${['c_7', 'c_8'].includes(id) ? ' edge-uncertain' : ''} edge-rec-unused`)
      expect(byId[id].label).toBeUndefined()
    }
    // Only the missed call with a box at both ends is drawn: handle_shipping → load_faq.
    const extra = edges.filter((e) => isMissedEdge(e.id))
    expect(extra).toEqual([expect.objectContaining({ id: 'missed:2', source: 's_10', target: 's_6', type: 'tour', className: 'edge-calls edge-rec-missed', label: '12×', selectable: false, deletable: false })])
    expect(edges).toHaveLength(flow().edges.length + 1)
    expect(flow().dirty).toBe(false)
  })

  it('works on the real answers for support_bot: every arrow used, nothing missed', () => {
    const realFlow = api.flow as Flow
    flow().load(realFlow, true)
    const realOverlay = api.overlay as Overlay
    const edges = styleEdges(flow().edges, [], undefined, undefined, realOverlay)
    expect(edges.map((e) => [e.id, e.className, e.label])).toEqual(flow().edges.map((e) => [e.id, 'edge-calls edge-rec-used', `${realOverlay.used_edges[e.id]}×`]))
    expect(realOverlay.missed).toEqual([])
  })

  it('combines with the walkthrough marks, and is gone without an overlay', () => {
    flow().load(map, true)
    const place = placeAt(recordedTour, 1)!
    const edges = styleEdges(flow().edges, [], undefined, place, overlay)
    expect(edges.find((e) => e.id === 'c_5')?.className).toBe('edge-calls edge-tour-active edge-rec-used')
    const plain = styleEdges(flow().edges, [], undefined, place, null)
    expect(plain.find((e) => e.id === 'c_5')).toMatchObject({ className: 'edge-calls edge-tour-active' })
    expect(plain.find((e) => e.id === 'c_5')?.label).toBeUndefined()
    expect(plain).toHaveLength(flow().edges.length)
  })

  it('the store holds the overlay only while a recording is shown', async () => {
    await playSaved()
    expect(player().overlay).not.toBeNull()
    act(() => flow().load(pipeline, true))
    expect(player().overlay).toBeNull()
  })
})

describe('player helpers', () => {
  it('label and note follow the source', () => {
    expect([sourceLabel(false), sourceLabel(true)]).toEqual(['Guess', 'Recorded run'])
    expect([noteFor(false), noteFor(true)]).toEqual([FIXED_NOTE, RECORDED_NOTE])
  })

  it('formats durations and the extra stop fields', () => {
    expect([850, 3000, 1500, 12_345, 15_480, 2_400_000, 1_250_000, 125_000_000].map(formatDuration)).toEqual(['850 µs', '3 ms', '1.5 ms', '12 ms', '15 ms', '2.4 s', '1.2 s', '125.0 s'])
    const stop = recordedTour.stops[0]
    expect(stopFacts(stop)).toEqual([])
    expect(stopFacts({ ...stop, text: 'Start: `main`.' })).toEqual(['Took 1.2 s'])
    expect(stopFacts({ ...stop, text: 'x', duration_us: null, repeats: 4 })).toEqual(['4 times in a row'])
    const { duration_us: _d, repeats: _r, preview: _p, ...guessed } = stop
    expect(stopFacts(guessed)).toEqual([])
    expect(stopPreview(guessed)).toBeNull()
  })
})
