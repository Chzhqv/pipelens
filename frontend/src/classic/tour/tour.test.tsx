// The walkthrough UI with a fake backend: bar, panel, highlight, edges, shortcuts, follow.
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { type EdgeProps, Position, ReactFlowProvider } from '@xyflow/react'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import { styleEdges } from '../canvas/edgeStyle'
import type { Flow } from '../../shared/api/types.gen'
import { useImportStore } from '../importer/importStore'
import { useFlowStore } from '../store/flowStore'
import realMap from './fixtures/support_bot.map.json'
import realStarts from './fixtures/support_bot.starts.json'
import { FIXED_NOTE, placeAt } from './player'
import { TourEdge } from './TourEdge'
import { useTourStore } from './tourStore'
import type { Tour, TourStart } from './types'

const sample = (name: string) =>
  JSON.parse(readFileSync(resolve(import.meta.dirname, `../../../../samples/flows/${name}`), 'utf8')) as Flow
// The map, start list and tour the backend makes for samples/support_bot without an API key
// (one box per function). The map and starts were written from backend/tests/importer/test_tour.py's
// map_of(SUPPORT_BOT); the tour is the backend's own snapshot.
const map = realMap as Flow
const starts = realStarts as TourStart[]
const tour = JSON.parse(readFileSync(resolve(import.meta.dirname, '../../../../backend/tests/importer/support_bot.tour.json'), 'utf8')) as Tour
const pipeline: Flow = { ...sample('qa_simple.json'), id: 'flow_made', meta: { mode: 'pipeline', origin: 'import', import_id: 'imp_test' } }

let requests: string[]

function fakeBackend() {
  const answer = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    requests.push(`${init?.method ?? 'GET'} ${url}`)
    if (url === '/api/health') return answer({ status: 'ok' })
    if (url === '/api/imports/imp_test/tour/starts') return answer(starts)
    if (url.startsWith('/api/imports/imp_test/tour?')) return answer(tour)
    if (url.startsWith('/api/imports/imp_test/source')) {
      const params = new URL(url, 'http://x').searchParams
      const start = Number(params.get('start'))
      const end = Number(params.get('end'))
      return answer({ file: params.get('file'), start, end, lines: Array.from({ length: end - start + 1 }, (_, i) => `line ${start + i}`) })
    }
    if (url === '/api/imports/imp_test') return answer({ id: 'imp_test', status: 'done', source: '/x/support_bot', warnings: [], no_entry_points: false, flow: map, error: null })
    return answer([])
  })
}

const flow = () => useFlowStore.getState()
const player = () => useTourStore.getState()
const bar = () => screen.getByRole('toolbar', { name: 'Walkthrough' })
const panel = () => screen.getByRole('region', { name: 'Walkthrough' })
const count = () => bar().querySelector('.tour-count')?.textContent

/** Open the map, press Walkthrough and pick main. */
async function startTour() {
  render(<App />)
  act(() => flow().load(map, true))
  fireEvent.click(screen.getByRole('button', { name: 'Walkthrough' }))
  const picker = within(bar()).getByRole('combobox', { name: /Start at/ })
  await waitFor(() => expect(picker).toBeEnabled())
  fireEvent.change(picker, { target: { value: 'fn:support_bot.main.main' } })
  await waitFor(() => expect(count()).toBe(`1 / ${tour.stops.length}`))
}

beforeEach(() => {
  requests = []
  localStorage.clear()
  useImportStore.setState({ views: {} })
  player().close()
  player().setSpeed(1)
  player().setFollow(true)
  flow().newFlow()
  fakeBackend()
})
afterEach(() => {
  player().close()
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('opening a walkthrough', () => {
  it('lists entry points first, then other functions, and loads the chosen tour', async () => {
    await startTour()
    const groups = [...bar().querySelectorAll('optgroup')].map((g) => [g.label, [...g.querySelectorAll('option')].map((o) => o.textContent)])
    const others = starts.filter((s) => s.reasons.length === 0).map((s) => s.label)
    expect(others).toHaveLength(12)
    expect(groups).toEqual([
      ['Entry points', ['main (support_bot/main.py)']],
      ['Other functions', others],
    ])
    expect(requests).toContain('GET /api/imports/imp_test/tour?start=fn%3Asupport_bot.main.main')
  })

  it('shows the fixed note the whole time, even before a start is picked', async () => {
    render(<App />)
    act(() => flow().load(map, true))
    fireEvent.click(screen.getByRole('button', { name: 'Walkthrough' }))
    expect(panel()).toHaveTextContent(FIXED_NOTE)
    expect(FIXED_NOTE).toBe(
      'This walkthrough is a guess from reading the code. Nothing was run. The real order can differ: branches, loops and dynamic calls are not known.',
    )
    await waitFor(() => expect(player().starts).not.toBeNull())
  })

  it('has no Walkthrough button on a pipeline', () => {
    render(<App />)
    act(() => flow().load(pipeline, true))
    expect(screen.queryByRole('button', { name: 'Walkthrough' })).not.toBeInTheDocument()
  })
})

describe('the bar', () => {
  it('Next, Back, Restart and the slider move the highlight', async () => {
    await startTour()
    expect(screen.getByTestId('node-s_5')).toHaveClass('node-tour-active')
    expect(within(bar()).getByRole('button', { name: 'Back' })).toBeDisabled()

    fireEvent.click(within(bar()).getByRole('button', { name: 'Next' }))
    fireEvent.click(within(bar()).getByRole('button', { name: 'Next' }))
    expect(count()).toBe(`3 / ${tour.stops.length}`)
    expect(screen.getByTestId('node-s_2')).toHaveClass('node-tour-active')
    expect(screen.getByTestId('node-s_5')).toHaveClass('node-tour-visited')
    expect(screen.getByTestId('node-s_5')).not.toHaveClass('node-tour-active')

    fireEvent.click(within(bar()).getByRole('button', { name: 'Back' }))
    expect(count()).toBe(`2 / ${tour.stops.length}`)
    expect(screen.getByTestId('node-s_4')).toHaveClass('node-tour-active')

    fireEvent.change(within(bar()).getByRole('slider', { name: 'Stop' }), { target: { value: '9' } })
    expect(count()).toBe(`9 / ${tour.stops.length}`)
    expect(screen.getByTestId('node-s_9')).toHaveClass('node-tour-active')

    fireEvent.click(within(bar()).getByRole('button', { name: 'Restart' }))
    expect(count()).toBe(`1 / ${tour.stops.length}`)
    fireEvent.change(within(bar()).getByRole('slider', { name: 'Stop' }), { target: { value: String(tour.stops.length) } })
    expect(within(bar()).getByRole('button', { name: 'Next' })).toBeDisabled()
  })

  it('Play runs to the end at 1.2 s per call and 0.5 s per return, then stops', async () => {
    await startTour()
    vi.useFakeTimers()
    fireEvent.click(within(bar()).getByRole('button', { name: 'Play' }))
    expect(within(bar()).getByRole('button', { name: 'Pause' })).toBeInTheDocument()
    act(() => vi.advanceTimersByTime(1199))
    expect(player().at).toBe(0)
    act(() => vi.advanceTimersByTime(1))
    expect(player().at).toBe(1)
    // Stop 6 (index 5) is a return... index 5 is "Back in classify_ticket": 0.5 s.
    act(() => player().jump(6))
    act(() => vi.advanceTimersByTime(500))
    expect(player().at).toBe(6)
    act(() => vi.advanceTimersByTime(60_000))
    expect(player().at).toBe(tour.stops.length - 1)
    expect(player().playing).toBe(false)
    expect(within(bar()).getByRole('button', { name: 'Play' })).toBeInTheDocument()
  })

  it('a faster speed shortens each stop; Pause stops the timer', async () => {
    await startTour()
    vi.useFakeTimers()
    fireEvent.change(within(bar()).getByRole('combobox', { name: /Speed/ }), { target: { value: '2' } })
    fireEvent.click(within(bar()).getByRole('button', { name: 'Play' }))
    act(() => vi.advanceTimersByTime(600))
    expect(player().at).toBe(1)
    fireEvent.click(within(bar()).getByRole('button', { name: 'Pause' }))
    act(() => vi.advanceTimersByTime(10_000))
    expect(player().at).toBe(1)
  })

  it('Close ends the tour and leaves the map as it was', async () => {
    await startTour()
    fireEvent.click(within(bar()).getByRole('button', { name: 'Next' }))
    fireEvent.click(within(bar()).getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('toolbar', { name: 'Walkthrough' })).not.toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Walkthrough' })).not.toBeInTheDocument()
    expect(document.querySelector('.node-tour-active, .node-tour-visited')).toBeNull()
    expect(flow().toFlow()).toEqual(map)
    expect(flow().dirty).toBe(false)
    expect(requests.filter((r) => !r.startsWith('GET'))).toEqual([])
  })

  it('opening another flow ends the tour', async () => {
    await startTour()
    act(() => flow().load(pipeline, true))
    expect(player().open).toBe(false)
    expect(player().tour).toBeNull()
  })

  it('clicking a box jumps to its first stop', async () => {
    await startTour()
    fireEvent.click(screen.getByTestId('node-s_12'))
    expect(count()).toBe(`23 / ${tour.stops.length}`)
  })
})

describe('the panel', () => {
  it('shows the text, the call stack and the badges', async () => {
    await startTour()
    expect(panel()).toHaveTextContent('Start: main. Read a ticket from the command line and print the reply.')
    expect(within(panel()).getByRole('navigation', { name: 'Call stack' })).toHaveTextContent('main')

    act(() => player().jump(9))
    expect(within(panel()).getByRole('navigation', { name: 'Call stack' })).toHaveTextContent('main › handle_ticket › route › handle_billing')
    expect([...panel().querySelectorAll('.tour-badge')].map((b) => b.textContent)).toEqual(['uncertain', '1 of 3'])
    expect(panel()).toHaveTextContent('One of 3 possible targets.')

    act(() => player().jump(19))
    expect([...panel().querySelectorAll('.tour-badge')].map((b) => b.textContent)).toEqual(['shown before'])
    expect(panel()).toHaveTextContent('Shown before at stop 10.')
    expect(panel()).toHaveTextContent(FIXED_NOTE)
  })

  it('the source panel shows the stop and marks the calling line', async () => {
    await startTour()
    act(() => player().jump(3)) // handle_ticket calls classify_ticket, main.py line 11
    const source = await screen.findByRole('region', { name: 'Source' })
    expect(source).toHaveTextContent('Source: classify_ticket')
    await waitFor(() => expect(source.querySelector('.source-line.focus')).toHaveTextContent('line 11'))
    expect(source.querySelectorAll('.source-line.focus')).toHaveLength(1)
    expect(requests).toContain('GET /api/imports/imp_test/source?file=support_bot%2Fmain.py&start=6&end=15')
  })
})

describe('the moving dot', () => {
  // jsdom measures no nodes, so React Flow draws no edges there: draw the edge type directly.
  const drawEdge = (id: string) =>
    render(
      <ReactFlowProvider>
        <svg>
          <TourEdge
            {...({ id, source: 'a', target: 'b', sourceX: 0, sourceY: 0, targetX: 100, targetY: 50, sourcePosition: Position.Right, targetPosition: Position.Left } as EdgeProps)}
          />
        </svg>
      </ReactFlowProvider>,
    )

  it('draws the plain arrow when no tour is open', () => {
    const { container } = drawEdge('c_3')
    expect(container.querySelectorAll('path.react-flow__edge-path')).toHaveLength(1)
    expect(screen.queryByTestId('tour-dot')).not.toBeInTheDocument()
  })

  it('travels the active edge, backwards on a return, and only there', () => {
    player().show(tour)
    act(() => player().jump(3)) // handle_ticket calls classify_ticket over c_3
    drawEdge('c_3')
    drawEdge('c_4')
    expect(screen.getAllByTestId('tour-dot')).toHaveLength(1)
    expect(screen.getByTestId('tour-dot')).toHaveAttribute('data-direction', 'forwards')
    act(() => player().jump(7)) // back in handle_ticket over c_3
    expect(screen.getByTestId('tour-dot')).toHaveAttribute('data-direction', 'backwards')
    act(() => player().jump(4)) // an LLM call: the dot stays in the box
    expect(screen.queryByTestId('tour-dot')).not.toBeInTheDocument()
  })

  it('is left out when the system asks for less motion; the highlight still moves', async () => {
    const matchMedia = (query: string) => ({ matches: query.includes('reduce'), media: query, addEventListener() {}, removeEventListener() {}, addListener() {}, removeListener() {}, onchange: null, dispatchEvent: () => false })
    vi.stubGlobal('matchMedia', matchMedia)
    await startTour()
    act(() => player().jump(3))
    drawEdge('c_3')
    expect(screen.getByTestId('node-s_2')).toHaveClass('node-tour-active')
    expect(screen.queryByTestId('tour-dot')).not.toBeInTheDocument()
  })
})

describe('shortcuts', () => {
  it('Space plays and pauses, arrows step, Esc closes', async () => {
    await startTour()
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    expect(player().at).toBe(2)
    fireEvent.keyDown(window, { key: 'ArrowLeft' })
    expect(player().at).toBe(1)
    fireEvent.keyDown(window, { key: ' ' })
    expect(player().playing).toBe(true)
    fireEvent.keyDown(window, { key: ' ' })
    expect(player().playing).toBe(false)
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(player().open).toBe(false)
  })

  it('do not fire while typing in a field', async () => {
    await startTour()
    const field = document.createElement('input')
    document.body.append(field)
    fireEvent.keyDown(field, { key: 'ArrowRight' })
    fireEvent.keyDown(field, { key: ' ' })
    fireEvent.keyDown(field, { key: 'Escape' })
    expect(player()).toMatchObject({ at: 0, playing: false, open: true })
    field.remove()
  })

  it('do nothing without a tour', () => {
    render(<App />)
    fireEvent.keyDown(window, { key: 'ArrowRight' })
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(player().open).toBe(false)
  })
})

describe('edges', () => {
  const uncertain = ['c_7', 'c_8', 'c_9']
  it('calls edges use the tour type and look the same without a tour', () => {
    flow().load(map, true)
    const plain = styleEdges(flow().edges, [], undefined)
    expect(plain.every((e) => e.type === 'tour' && e.markerEnd)).toBe(true)
    expect(plain.map((e) => e.className)).toEqual(flow().edges.map((e) => (uncertain.includes(e.id) ? 'edge-calls edge-uncertain' : 'edge-calls')))
  })

  it('mark the active and the visited edges', () => {
    flow().load(map, true)
    const edges = styleEdges(flow().edges, [], undefined, placeAt(tour, 7)!) // handle_ticket calls route over c_4
    const marked = Object.fromEntries(edges.filter((e) => e.className!.includes('tour')).map((e) => [e.id, e.className]))
    expect(marked).toEqual({
      c_2: 'edge-calls edge-tour-visited',
      c_3: 'edge-calls edge-tour-visited',
      c_4: 'edge-calls edge-tour-active',
      c_5: 'edge-calls edge-tour-visited',
    })
  })

  it('leave pipeline edges alone', () => {
    flow().load(pipeline, true)
    const before = flow().edges
    expect(styleEdges(before, [], undefined, placeAt(tour, 7)!)).toEqual(before)
  })
})
