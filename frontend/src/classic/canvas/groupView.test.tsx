// The group view of big maps in the app: boxes, expand and collapse, tours, selection; small maps unchanged.
import { type EdgeProps, Position, ReactFlowProvider } from '@xyflow/react'
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import type { Flow } from '../../shared/api/types.gen'
import { useImportStore } from '../importer/importStore'
import { useFlowStore } from '../store/flowStore'
import { bigTestMap, bigTour, fileName, wideTestMap } from '../test/bigMap'
import realMap from '../tour/fixtures/support_bot.map.json'
import { useTourStore } from '../tour/tourStore'
import { TourEdge } from '../tour/TourEdge'
import { fileGroupId } from './groups'

let requests: string[]

function fakeBackend() {
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    requests.push(`${init?.method ?? 'GET'} ${url}`)
    if (url === '/api/health') return new Response(JSON.stringify({ status: 'ok' }))
    if (url.includes('/source')) {
      const params = new URL(url, 'http://x').searchParams
      const start = Number(params.get('start'))
      const end = Number(params.get('end'))
      return new Response(JSON.stringify({ file: params.get('file'), start, end, lines: Array.from({ length: end - start + 1 }, (_, i) => `line ${start + i}`) }))
    }
    return new Response(JSON.stringify([]))
  })
}

const flow = () => useFlowStore.getState()
const player = () => useTourStore.getState()
const groupBoxes = () => [...document.querySelectorAll('.group-box')]
const frames = () => [...document.querySelectorAll('.group-frame')]
const steps = () => [...document.querySelectorAll('[data-testid^="node-s_"]')]
const box = (file: string) => screen.getByTestId(`group-${file}`)
/** A button inside a node, by its label. jsdom measures nothing, so React Flow keeps nodes hidden and role queries cannot see them. */
const inNode = (label: string) => {
  const found = document.querySelector<HTMLButtonElement>(`button[aria-label="${label}"]`)
  if (!found) throw new Error(`no button "${label}"`)
  return found
}
const FIRST = fileName(0, 5) // shop/mod_00.py, holds s_1 …
const SECOND = fileName(1, 5)

async function openBig(map: Flow = bigTestMap()) {
  render(<App />)
  act(() => flow().load(map, true))
  await waitFor(() => expect(groupBoxes().length).toBeGreaterThan(0))
  return map
}

/** The map, the dirty flag and the requests: nothing changed. */
function expectUntouched(map: Flow) {
  expect(flow().toFlow()).toEqual(map)
  expect(flow().dirty).toBe(false)
  expect(requests.filter((r) => !r.startsWith('GET'))).toEqual([])
}

beforeEach(() => {
  requests = []
  localStorage.clear()
  useImportStore.setState({ views: {} })
  player().close()
  flow().newFlow()
  fakeBackend()
})
afterEach(() => {
  player().close()
  vi.unstubAllGlobals()
})

describe('a big map', () => {
  it('opens as 24 file boxes with names, counts and marks, and no steps', async () => {
    const map = await openBig()
    expect(groupBoxes()).toHaveLength(24)
    expect(steps()).toHaveLength(0)
    const first = box(FIRST)
    expect(first).toHaveTextContent('mod_00.py')
    expect(first).toHaveTextContent('10 steps')
    expect(within(first).getByTitle('Holds an entry point')).toBeInTheDocument()
    expect(document.querySelectorAll('.group-mark-llm').length).toBeGreaterThan(0)
    expect(document.querySelectorAll('.group-mark-http').length).toBeGreaterThan(0)
    // One language in the map: no language badges on the boxes.
    expect(first.querySelector('.lang-badge')).toBeNull()
    expectUntouched(map)
  })

  it('over 40 files opens as folders', async () => {
    await openBig(wideTestMap())
    expect(groupBoxes()).toHaveLength(7)
    expect(screen.getByTestId('group-shop/api')).toHaveTextContent('shop/api/')
    fireEvent.doubleClick(screen.getByTestId('group-shop/api'))
    await waitFor(() => expect(screen.getByTestId('frame-shop/api')).toBeInTheDocument())
    expect(groupBoxes()).toHaveLength(6 + 7) // the other folders, and the files of shop/api
  })

  it('names the languages on each box when the map has more than one', async () => {
    const map = bigTestMap()
    map.nodes = map.nodes.map((n, i) => (n.type === 'step' && i < 10 ? { ...n, settings: { ...n.settings, language: 'typescript' } } : n))
    await openBig(map)
    expect(within(box(FIRST)).getByText('TypeScript')).toBeInTheDocument()
    expect(within(box(SECOND)).getByText('Python')).toBeInTheDocument()
  })
})

describe('expand and collapse', () => {
  it('double-click opens a group as a frame with its steps; Collapse closes it', async () => {
    const map = await openBig()
    fireEvent.doubleClick(box(FIRST))
    await waitFor(() => expect(screen.getByTestId(`frame-${FIRST}`)).toBeInTheDocument())
    expect(screen.getByTestId(`frame-${FIRST}`)).toHaveTextContent(FIRST)
    expect(steps()).toHaveLength(10)
    expect(screen.getByTestId('node-s_1')).toBeInTheDocument()
    expect(groupBoxes()).toHaveLength(23)

    fireEvent.click(inNode(`Collapse ${FIRST}`))
    await waitFor(() => expect(frames()).toHaveLength(0))
    expect(groupBoxes()).toHaveLength(24)
    expectUntouched(map)
  })

  it('"Expand" on a box opens it too', async () => {
    await openBig()
    fireEvent.click(inNode(`Expand ${SECOND}`))
    await waitFor(() => expect(screen.getByTestId(`frame-${SECOND}`)).toBeInTheDocument())
  })

  it('Expand all shows all 220 steps; Collapse all goes back to the boxes', async () => {
    const map = await openBig()
    fireEvent.click(screen.getByRole('button', { name: 'Expand all' }))
    await waitFor(() => expect(steps()).toHaveLength(220))
    expect(frames()).toHaveLength(24)
    expect(groupBoxes()).toHaveLength(0)
    fireEvent.click(screen.getByRole('button', { name: 'Collapse all' }))
    await waitFor(() => expect(groupBoxes()).toHaveLength(24))
    expect(steps()).toHaveLength(0)
    expectUntouched(map)
  })

  it('selecting a step in an open group selects it in the map (Make runnable, the source panel)', async () => {
    await openBig()
    fireEvent.doubleClick(box(FIRST))
    await waitFor(() => expect(screen.getByTestId('node-s_2')).toBeInTheDocument())
    fireEvent.click(screen.getByTestId('node-s_2'))
    await waitFor(() => expect(flow().nodes.find((n) => n.selected)?.id).toBe('s_2'))
    expect(await screen.findByRole('region', { name: 'Source' })).toHaveTextContent('Source: fn_2')
    expect(flow().dirty).toBe(false)
  })
})

describe('walkthroughs', () => {
  it('a stop inside a collapsed group opens it first; the group shows visited marks after', async () => {
    const map = await openBig()
    const across = map.edges!.find((e) => e.source === 's_1' && !e.target.match(/^s_(2|3|4|5|6|7|8|9|10)$/))!
    act(() => player().show(bigTour(map, ['s_1', 's_2', across.target])))
    await waitFor(() => expect(screen.getByTestId('node-s_1')).toHaveClass('node-tour-active'))
    expect(screen.getByTestId(`frame-${FIRST}`)).toBeInTheDocument()

    act(() => player().next())
    act(() => player().next())
    await waitFor(() => expect(screen.getByTestId(`node-${across.target}`)).toHaveClass('node-tour-active'))
    // The user closes the first file again: its box carries the visited mark.
    fireEvent.click(inNode(`Collapse ${FIRST}`))
    await waitFor(() => expect(box(FIRST)).toHaveClass('node-tour-visited'))
    expectUntouched(map)
  })

  it('a collapsed group shows the active mark when the user closes the group of the stop', async () => {
    const map = await openBig()
    act(() => player().show(bigTour(map, ['s_1', 's_2'])))
    await waitFor(() => expect(screen.getByTestId(`frame-${FIRST}`)).toBeInTheDocument())
    fireEvent.click(inNode(`Collapse ${FIRST}`))
    await waitFor(() => expect(box(FIRST)).toHaveClass('node-tour-active'))
  })

  it('clicking a collapsed group jumps to the first stop inside it', async () => {
    const map = await openBig()
    const across = map.edges!.find((e) => e.source === 's_1' && !e.target.match(/^s_(2|3|4|5|6|7|8|9|10)$/))!
    const target = map.nodes.find((n) => n.id === across.target)!
    const file = target.source_refs![0].file
    act(() => player().show(bigTour(map, ['s_1', 's_2', across.target])))
    await waitFor(() => expect(screen.getByTestId(`frame-${FIRST}`)).toBeInTheDocument())
    fireEvent.click(box(file))
    await waitFor(() => expect(player().at).toBe(2))
    await waitFor(() => expect(screen.getByTestId(`frame-${file}`)).toBeInTheDocument())
  })
})

describe('the moving dot', () => {
  it('travels a merged arrow when the edge of the stop is one of the arrows behind it', () => {
    const map = bigTestMap()
    const across = map.edges!.find((e) => e.source === 's_1' && !e.target.match(/^s_(2|3|4|5|6|7|8|9|10)$/))!
    player().show(bigTour(map, ['s_1', across.target]))
    act(() => player().next())
    const draw = (id: string, tourEdges: string[]) =>
      render(
        <ReactFlowProvider>
          <svg>
            <TourEdge
              {...({ id, data: { tourEdges }, source: 'a', target: 'b', sourceX: 0, sourceY: 0, targetX: 100, targetY: 50, sourcePosition: Position.Right, targetPosition: Position.Left } as unknown as EdgeProps)}
            />
          </svg>
        </ReactFlowProvider>,
      )
    draw('merged:a->b', ['c_x', across.id])
    draw('merged:c->d', ['c_y'])
    expect(screen.getAllByTestId('tour-dot')).toHaveLength(1)
  })
})

describe('small maps', () => {
  it('render exactly the same nodes as before: no group code in the way', async () => {
    const map = realMap as Flow
    render(<App />)
    act(() => flow().load(map, true))
    const ids = [...document.querySelectorAll('.react-flow__node')].map((n) => n.getAttribute('data-id'))
    expect(ids).toEqual(flow().nodes.map((n) => n.id))
    expect(groupBoxes()).toHaveLength(0)
    expect(screen.queryByRole('button', { name: 'Expand all' })).not.toBeInTheDocument()
    expectUntouched(map)
  })

  it('a big map, then a small one: the small one shows as itself', async () => {
    await openBig()
    act(() => flow().load(realMap as Flow, true))
    await waitFor(() => expect(groupBoxes()).toHaveLength(0))
    expect(document.querySelectorAll('.react-flow__node')).toHaveLength(13)
    expect(fileGroupId('x')).toBe('group:file:x')
  })
})
