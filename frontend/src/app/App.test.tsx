import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { StrictMode } from 'react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { useRun } from '../model/run'
import { useWorkspace } from '../model/workspace'
import { fakeServer, later, linkedProject, overlays } from '../shared/test/server'
import App from './App'

const a = linkedProject([3, 2, 2], 'imp_a')
const b = linkedProject([2, 2], 'imp_b')
const serve = (more: Record<string, unknown> = {}) =>
  fakeServer({ 'GET /imports': [], 'GET /imports/imp_a/graph': a, 'GET /imports/imp_b/graph': b, ...more })
/** The title of the details panel: what is looked at. */
const looked = (name: string) => waitFor(() => within(screen.getByRole('complementary', { name: 'Details' })).getByRole('heading', { level: 2, name }))
const view = (name: string) => waitFor(() => expect(screen.getByRole('tab', { name })).toHaveAttribute('aria-selected', 'true'))
const press = (key: string, more = {}) => fireEvent.keyDown(document.activeElement ?? document.body, { key, ...more })
const go = (hash: string) => act(() => void (location.hash = hash))

beforeEach(() => {
  overlays()
  vi.stubGlobal('requestAnimationFrame', () => 1)
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
  localStorage.clear()
})
afterEach(() => {
  cleanup() // before the project is closed under it
  useRun.getState().reset()
  useWorkspace.getState().close()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

it('a reload brings the same view and the same function, also while developing', async () => {
  serve()
  history.replaceState(null, '', `#/imp_a/overview?${new URLSearchParams({ at: a.functions[4].id })}`)
  render(<StrictMode><App /></StrictMode>)
  await looked('p1_f1')
  await view('Overview')
  expect(document.title).toBe('a · pipelens')
})

it('back and forward bring the view and what was looked at', async () => {
  serve()
  history.replaceState(null, '', '#/imp_a/overview?at=part%3Adir%3Apart0')
  render(<App />)
  await looked('part0')
  press('2')
  await view('Diagram')
  act(() => useWorkspace.getState().look({ kind: 'part', index: 1 }))
  await looked('part1')
  const [diagram, pages] = [location.hash, history.length]
  act(() => history.back())
  await view('Overview')
  await looked('part0')
  expect(history.length).toBe(pages)
  act(() => history.forward())
  await view('Diagram')
  await looked('part1')
  expect(location.hash).toBe(diagram)
})

it('shows the project that was opened last, whichever answers first, and the address names it', async () => {
  const slow = later<unknown>()
  serve({ 'GET /imports/imp_a/graph': slow.answer })
  history.replaceState(null, '', '#/imp_a/overview')
  render(<App />)
  go('#/imp_b/diagram')
  await looked('b')
  slow.give(a)
  await slow.answer
  go('#/imp_b/overview')
  await view('Overview')
  await looked('b')
  expect(location.hash).toBe('#/imp_b/overview')
  serve()
  go('#/imp_a/diagram')
  await looked('a')
  expect(location.hash).toBe('#/imp_a/diagram')
})

it('says why a project cannot be opened, and leads back', async () => {
  serve()
  history.replaceState(null, '', '#/imp_gone/overview')
  render(<App />)
  expect(await screen.findByRole('alert')).toHaveTextContent('The test has no answer')
  expect(screen.getByRole('link', { name: 'All projects' })).toHaveAttribute('href', '#/')
})

it('leaves the run behind with the project', async () => {
  const events = 'GET /imports/imp_a/recordings/r/events'
  const server = serve({ [events]: { status: 'running', cursor: 'x', events: [], more: false } })
  history.replaceState(null, '', '#/imp_a/overview')
  render(<App />)
  await looked('a')
  act(() => void useRun.getState().watch({ id: 'r', command: 'python r.py' } as never))
  await waitFor(() => expect(server.asked(events).length).toBeGreaterThan(0))
  go('#/')
  expect(await screen.findByRole('textbox', { name: 'Folder or git address' })).toBeVisible()
  expect([useRun.getState().shown, useRun.getState().live]).toEqual([null, false])
})

it('Ctrl+K finds a function by keyboard, and the focus goes back', async () => {
  serve()
  history.replaceState(null, '', '#/imp_a/overview')
  render(<App />)
  await looked('a')
  const opener = screen.getByRole('button', { name: /^Search/ })
  opener.focus()
  press('k', { ctrlKey: true })
  const field = screen.getByRole('combobox', { name: /Find a function/ })
  expect(field).toHaveFocus()
  fireEvent.change(field, { target: { value: 'p2_f' } })
  await screen.findByRole('option', { name: /p2_f1/ })
  press('ArrowDown')
  press('Enter')
  await looked('p2_f1')
  expect(screen.queryByRole('dialog', { name: 'Search' })).toBeNull()
  expect(opener).toHaveFocus()
  press('k', { ctrlKey: true })
  fireEvent(screen.getByRole('dialog', { name: 'Search' }), new Event('close')) // what Escape does in a browser
  expect(screen.queryByRole('dialog', { name: 'Search' })).toBeNull()
  expect(opener).toHaveFocus()
})

it('keys step through a run and go one level up, but not while typing', async () => {
  const stop = (kind: string, f: number, depth: number) => ({ kind, function: a.functions[f].id, depth, line: 1, confidence: 'exact', option: null })
  serve({ 'GET /imports/imp_a/tour': { stops: [stop('enter', 0, 0), stop('enter', 3, 1)], cut: null } })
  history.replaceState(null, '', '#/imp_a/overview')
  render(<App />)
  await looked('a')
  await act(() => useRun.getState().trace(a.functions[0].id, 'p0_f0'))
  press('.')
  await looked('p0_f0')
  press('.')
  await looked('p1_f0')
  press(',')
  await looked('p0_f0')
  screen.getByRole('searchbox').focus()
  press('.')
  await looked('p0_f0')
  act(() => (document.activeElement as HTMLElement).blur())
  press('Escape')
  await looked('file0.py')
})
