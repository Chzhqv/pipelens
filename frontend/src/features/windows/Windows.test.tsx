import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { buildGraph, type Graph } from '../../model/graph'
import { clock, followsRun, stepBy, useRun } from '../../model/run'
import { setStage, toggleWindows, useStage } from '../../model/stage'
import { useWorkspace } from '../../model/workspace'
import { madeUpProject } from '../../shared/test/project'
import { fakeServer } from '../../shared/test/server'
import Windows from './Windows'

/** Part 0 has start and load, part 1 has save. start calls load on line 2, and save on line 3; load calls save on line 12. */
const CODE: Record<number, string[]> = { 1: ['def start():', '    data = load("x")', '    save(data)'], 11: ['def load(name):', '    return save(name)'], 21: ['def save(x):', '    return x'] }

function project(): Graph {
  const raw = madeUpProject([2, 1])
  const names = ['start', 'load', 'save']
  raw.functions.forEach((f, i) => Object.assign(f, { name: names[i], line: i * 10 + 1, end_line: i * 10 + CODE[i * 10 + 1].length }))
  raw.calls = { caller: [0, 0, 1], callee: [1, 2, 2], line: [2, 3, 12], confidence: [0, 0, 0] }
  return buildGraph(raw)
}

let close = () => {}
beforeEach(() => {
  const graph = project()
  const stop = (kind: string, f: number, line: number, depth: number) => ({ kind, function: graph.functions[f].id, line, depth, confidence: 'exact' })
  fakeServer({
    'GET /imports/imp_test/source': ({ query }: { query: URLSearchParams }) => ({ lines: CODE[Number(query.get('start'))] }),
    'GET /imports/imp_test/tour': { stops: [stop('enter', 0, 1, 0), stop('enter', 1, 2, 1), stop('enter', 2, 12, 2), stop('return', 1, 12, 1), stop('return', 0, 2, 0)], cut: null },
  })
  useWorkspace.setState({ graph, importId: 'imp_test', status: 'ready' })
  close = setStage({ boxes: graph.parts.map((_, index) => ({ target: { kind: 'part', index }, quiet: false })), boxOf: graph.partOf })
  render(<Windows />)
})
afterEach(() => {
  cleanup()
  useRun.getState().reset()
  close()
  useWorkspace.getState().close()
  if (!useStage.getState().windows) toggleWindows()
  vi.unstubAllGlobals()
})

const look = (index: number) => act(() => useWorkspace.getState().look({ kind: 'function', index }))
const marked = (look: string) => [...document.querySelectorAll(`.snippet-mark.is-${look}`)].map((mark) => mark.textContent)

it('says beside each part what most code goes through, and what that calls', () => {
  const first = within(screen.getByRole('group', { name: /^part0/ }))
  expect(first.getAllByTitle(/\d connection/).map((row) => row.textContent)).toEqual(['start2', 'load2'])
  expect(first.getByText('calls load, save')).toBeVisible()
  expect(screen.getByRole('group', { name: /^part1/ })).toHaveTextContent('save2')
})

it('goes from call to call: the pressed one leads to the next piece of code, in the window of its part', async () => {
  look(0)
  fireEvent.click(await screen.findByRole('button', { name: 'Go to load' }))
  expect(useWorkspace.getState().target).toEqual({ kind: 'function', index: 1 })
  expect(marked('chosen')).toEqual(['load'])
  // One in start, and one in load, whose code comes a moment later.
  await waitFor(() => expect(screen.getAllByRole('button', { name: 'Go to save' })).toHaveLength(2))
  fireEvent.click(screen.getAllByRole('button', { name: 'Go to save' })[1])
  await waitFor(() => expect(marked('chosen')).toEqual(['load', 'save']))
  expect(within(screen.getByRole('group', { name: 'Code in part1' })).getByRole('button', { name: 'save' })).toBeVisible()
  // Every call has the end it leads to, for the line between them.
  expect([...document.querySelectorAll('[data-call]')].map((e) => (e as HTMLElement).dataset.call)).toEqual(['0', '1'])
  expect([...document.querySelectorAll('[data-frame]')].map((e) => (e as HTMLElement).dataset.frame)).toEqual(['0', '1', '2'])
})

it('shows in a run the code that is called now, and where it goes next', async () => {
  await act(() => useRun.getState().trace('fn:start', 'start'))
  act(() => clock.pause())
  act(() => stepBy(1))
  await waitFor(() => expect(marked('next')).toEqual(['load']))
  act(() => stepBy(1))
  await waitFor(() => expect(marked('now')).toEqual(['load']))
  await waitFor(() => expect(marked('next')).toEqual(['save']))
  expect(followsRun(useRun.getState(), useWorkspace.getState().target)).toBe(true)
  // Something else is looked at: the windows show that, and come back to the run with the next step.
  look(2)
  expect(marked('now')).toEqual([])
  act(() => stepBy(1))
  await waitFor(() => expect(marked('now')).toEqual(['load', 'save']))
})

it('can be turned off with a key, and is off then for the next visit too', () => {
  fireEvent.keyDown(window, { key: 'w' })
  expect(screen.queryByRole('group')).toBeNull()
  expect(localStorage.getItem('pipelens.windows')).toBe('0')
  fireEvent.click(screen.getByRole('button', { name: 'Show the windows' }))
  expect(screen.getAllByRole('group')).toHaveLength(2)
})

it('keeps the wheel over a window for itself, and passes on what began on the stage', async () => {
  look(0)
  await screen.findByRole('button', { name: 'Go to load' })
  const below = vi.fn()
  document.body.addEventListener('wheel', below)
  document.elementsFromPoint = () => [document.body]
  const turn = (on: Element, more: WheelEventInit = {}) => {
    const event = new WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: 60, ...more })
    on.dispatchEvent(event)
    return event
  }
  const code = screen.getByRole('group', { name: 'Code in part0' })
  const zoomed = turn(code, { ctrlKey: true })
  expect(zoomed.defaultPrevented).toBe(true) // or the browser zooms the page
  expect(below.mock.calls.every(([event]) => event === zoomed)).toBe(true) // no copy for the map
  document.body.removeEventListener('wheel', below)
})

it('scrolls through the whole function once the wheel turns over its code', async () => {
  const lines = ['def start():', '    data = load(1)', ...Array.from({ length: 30 }, (_, i) => `    step(${i})`)]
  CODE[1] = lines
  useWorkspace.getState().graph!.functions[0].end_line = 32
  look(0)
  await waitFor(() => expect(document.querySelectorAll('[data-row]').length).toBeGreaterThan(2))
  const code = document.querySelector<HTMLElement>('[data-code]')!
  const shown = () => code.querySelectorAll('[data-row]').length
  expect(shown()).toBeLessThan(12)
  act(() => void code.dispatchEvent(new WheelEvent('wheel', { bubbles: true, cancelable: true, deltaY: 60 })))
  expect(shown()).toBe(32)
  expect(code).toHaveAttribute('data-scroll')
  look(1) // another call: a few lines around it again
  await waitFor(() => expect(document.querySelector('[data-scroll]')).toBeNull())
})

it('beside a view the code stands in the order of the calls, also when a part comes twice', async () => {
  cleanup()
  close()
  const graph = useWorkspace.getState().graph!
  close = setStage({ boxes: graph.parts.map((_, index) => ({ target: { kind: 'part', index }, quiet: false, docked: true })), boxOf: [0, 1, 0], beside: true })
  render(<Windows />)
  expect(useStage.getState().beside).toEqual([])
  await act(() => useRun.getState().trace('fn:start', 'start'))
  act(() => clock.pause())
  act(() => void useRun.setState({ step: 2 }))
  const names = () => screen.getAllByRole('group', { name: /^Code in/ }).map((window) => window.getAttribute('aria-label'))
  expect(names()).toEqual(['Code in part0', 'Code in part1', 'Code in part0'])
  expect(useStage.getState().beside).toEqual([0, 1, 0])
  act(toggleWindows)
  expect(useStage.getState().beside).toEqual([])
})
