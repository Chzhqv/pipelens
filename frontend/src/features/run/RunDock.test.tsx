import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { useRun } from '../../model/run'
import { useWorkspace } from '../../model/workspace'
import type { RecordedEvent, Recording } from '../../shared/api/types.gen'
import { type Asked, fakeServer, later, linkedProject, overlays, Refusal } from '../../shared/test/server'
import { RunDock } from './RunDock'

const BASE = '/imports/imp_test/recordings'
const project = linkedProject()
const id = (f: number) => project.functions[f].id
const recording = (name: string, more: Partial<Recording> = {}): Recording => ({
  id: name, import_id: 'imp_test', language: 'python', command: `python ${name}.py`, env_names: [], previews: false, status: 'finished', exit_code: 0,
  started_at: '2026-12-17T08:00:00Z', duration_ms: 12, event_count: 4, dropped: 0, note: null, stderr_tail: null, events: [], ...more,
})
const event = (n: number, kind: RecordedEvent['kind'], f: number, depth: number, call: number | null = null): RecordedEvent => ({
  n, kind, name: project.functions[f].name, file: '', line: 1, t_us: n * 100, depth, function: id(f), call,
})
const EVENTS = [event(0, 'call', 0, 0), event(1, 'call', 1, 1), event(2, 'return', 1, 1, 1), event(3, 'return', 0, 0, 0)]
/** As the server answers: the events only when they are asked for. */
const whole = (name: string, events: RecordedEvent[], more: Partial<Recording> = {}) => ({ query }: Asked) =>
  recording(name, { ...more, events: query.get('events') === 'true' ? events : [] })
const stop = (kind: string, f: number, depth: number) => ({ kind, function: id(f), depth, line: 1, confidence: 'exact', option: null })

async function open(routes: Record<string, unknown> = {}) {
  const server = fakeServer({
    'GET /imports/imp_test/graph': project,
    'GET /imports/imp_test': { recordable: ['python'] },
    'GET /imports/imp_test/tour/starts': [{ function: id(0), node_id: '', label: 'p0_f0', reasons: ['main function'] }],
    [`GET ${BASE}`]: [],
    ...routes,
  })
  await useWorkspace.getState().open('imp_test')
  await useRun.getState().loadLists()
  render(<RunDock />)
  return server
}
const button = (name: string | RegExp) => screen.getByRole('button', { name })
/** Opens the menu of runs and presses a button in it. */
const choose = (name: string | RegExp) => {
  fireEvent.click(button(/^(Show a|Other) run$/))
  expect(button(/^(Show a|Other) run$/)).toHaveAttribute('aria-expanded', 'true')
  fireEvent.click(button(name))
}
const slider = () => screen.findByRole('slider')
const openCalls = () => within(screen.getByRole('list', { name: 'Open calls' })).getAllByRole('button').map((b) => b.textContent)

beforeEach(() => {
  overlays()
  // The clock stands still: the tests step by hand.
  vi.stubGlobal('requestAnimationFrame', () => 1)
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null)
})
afterEach(() => {
  cleanup() // before the project is closed under it
  useRun.getState().reset()
  useWorkspace.getState().close()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

it('shows a trace, says that it is not a real run, and goes step by step', async () => {
  await open({ 'GET /imports/imp_test/tour': { stops: [stop('enter', 0, 0), stop('enter', 1, 1), stop('return', 0, 0), stop('return', 0, 0)], cut: null } })
  choose(/p0_f0.*7 functions, main function/)
  expect(await slider()).toHaveAttribute('aria-valuetext', 'Step 0 of 4')
  expect(screen.getByText('worked out by reading the code, not a real run')).toBeVisible()
  fireEvent.click(button('Next call'))
  expect(openCalls()).toEqual(['p0_f0'])
  fireEvent.keyDown(await slider(), { key: 'ArrowRight' })
  expect(openCalls()).toEqual(['p0_f0', 'p0_f1'])
  expect(await slider()).toHaveAttribute('aria-valuetext', 'Step 2 of 4, p0_f1')
  fireEvent.click(button('Previous call'))
  expect(openCalls()).toEqual(['p0_f0'])
  expect(useWorkspace.getState().target).toEqual({ kind: 'function', index: 0 })
  fireEvent.keyDown(await slider(), { key: 'End' })
  expect((await slider()).getAttribute('aria-valuenow')).toBe((await slider()).getAttribute('aria-valuemax'))
  fireEvent.click(button('Close the run'))
  expect(screen.queryByRole('slider')).toBeNull()
})

it('traces one task of an entry point, and says which', async () => {
  const task = { id: 't 1', label: 'post', function: id(0), line: 4, calls: [id(1)] }
  const server = await open({
    'GET /imports/imp_test/tour/starts': [{ function: id(0), node_id: '', label: 'p0_f0', reasons: ['main function'], tasks: [task] }],
    'GET /imports/imp_test/tour': { import_id: 'imp_test', start: id(0), source: 'static', stops: [stop('enter', 0, 0), stop('enter', 1, 1)], cut: null, task: 'post' },
  })
  choose(/^post/)
  await slider()
  expect(screen.getByText('p0_f0 › post')).toBeVisible()
  expect(server.asked('GET /imports/imp_test/tour').map((a) => a.query.get('task'))).toEqual(['t 1'])
})

it('shows a recording with its real times, and why it is shorter than the run', async () => {
  await open({ [`GET ${BASE}`]: [recording('a', { dropped: 7 })], [`GET ${BASE}/a`]: whole('a', EVENTS, { dropped: 7 }) })
  choose(/^python a.py/)
  expect(await slider()).toHaveAttribute('aria-valuetext', 'Step 0 of 4')
  expect(screen.getByText(/7 events were not kept/)).toBeVisible()
  fireEvent.click(button('Next call'))
  fireEvent.click(button('Next call'))
  expect(screen.getByText(/2 \/ 4 · 100 µs/)).toBeVisible()
})

it('lists the calls the map does not have, and goes to them', async () => {
  const events = [event(0, 'call', 0, 0), event(1, 'call', 2, 1), event(2, 'return', 2, 1, 1), event(3, 'return', 0, 0, 0)]
  await open({ [`GET ${BASE}`]: [recording('a')], [`GET ${BASE}/a`]: whole('a', events) })
  choose(/^python a.py/)
  fireEvent.click(await screen.findByRole('button', { name: '1 call not on the map' }))
  fireEvent.click(button(/p0_f0 → p0_f2/))
  expect(useWorkspace.getState().target).toEqual({ kind: 'function', index: 2 })
  expect(openCalls()).toEqual(['p0_f0', 'p0_f2'])
})

it('shows what the program wrote when nothing of it was recorded', async () => {
  await open({ [`GET ${BASE}`]: [recording('a', { status: 'failed', stderr_tail: 'ModuleNotFoundError' })], [`GET ${BASE}/a`]: recording('a') })
  choose(/^python a.py/)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Nothing in this run belongs to a function of the map.*ModuleNotFoundError/)
})

it('says when a recording could not be deleted', async () => {
  await open({ [`GET ${BASE}`]: [recording('a')], [`DELETE ${BASE}/a`]: new Refusal(409, 'It is still in use.') })
  choose('Delete the recording of python a.py')
  fireEvent.click(button('Delete it?'))
  expect(await screen.findByRole('alert')).toHaveTextContent('It is still in use.')
})

it('follows a running program from where it was, and stops asking when it has ended', async () => {
  let ended = false
  const news: Record<string, unknown> = {
    first: { status: 'running', cursor: 'c1', events: EVENTS.slice(0, 1), more: false },
    c1: { status: 'running', cursor: 'c2', events: EVENTS.slice(1, 2), more: false },
    c2: { status: 'finished', cursor: 'c3', events: EVENTS.slice(2), more: false },
  }
  const server = await open({
    [`GET ${BASE}`]: () => [recording('a', { status: ended ? 'finished' : 'running' })],
    [`GET ${BASE}/a/events`]: ({ query }: Asked) => {
      const after = query.get('after') ?? 'first'
      ended = after === 'c2'
      return news[after]
    },
  })
  const lists = server.asked(`GET ${BASE}`).length
  choose(/^python a.py/)
  expect(await screen.findByRole('button', { name: 'Stop the program' })).toBeVisible()
  // The lists are asked for once more after the last question for news.
  await waitFor(() => expect(server.asked(`GET ${BASE}`)).toHaveLength(lists + 1))
  await waitFor(() => expect(screen.queryByRole('button', { name: 'Stop the program' })).toBeNull())
  expect(server.asked(`GET ${BASE}/a/events`).map((a) => a.query.get('after'))).toEqual([null, 'c1', 'c2'])
  expect((await slider()).getAttribute('aria-valuemax')).toBe('4')
})

it('goes on following a second program after the first one was left', async () => {
  let asked = 0
  const server = await open({
    [`GET ${BASE}`]: [recording('a', { status: 'running' }), recording('b', { status: 'running' })],
    [`GET ${BASE}/a/events`]: { status: 'running', cursor: 'x', events: EVENTS.slice(0, 1), more: false },
    [`GET ${BASE}/b/events`]: () => ({ status: ++asked < 5 ? 'running' : 'finished', cursor: `${asked}`, events: asked === 5 ? EVENTS : [], more: false }),
  })
  choose(/^python a.py/)
  await slider()
  choose(/^python b.py/)
  await waitFor(() => expect(server.asked(`GET ${BASE}/b/events`)).toHaveLength(5))
  expect(await slider()).toHaveAttribute('aria-valuemax', '4')
})

it('says that a program is being built before it runs', async () => {
  const built = later<unknown>()
  const answers = [{ status: 'building', cursor: 'x', events: [], more: false }, built.answer]
  await open({ [`GET ${BASE}`]: [recording('a', { status: 'building' })], [`GET ${BASE}/a/events`]: () => answers.shift() })
  choose(/^python a.py/)
  expect(await screen.findByText('building the program')).toBeVisible()
  built.give({ status: 'finished', cursor: 'y', events: EVENTS, more: false })
  expect(await slider()).toBeVisible()
  await waitFor(() => expect(screen.queryByText('building the program')).toBeNull())
})

it('a program that ends without a step says so', async () => {
  await open({
    [`GET ${BASE}`]: [recording('a', { status: 'running', stderr_tail: 'SyntaxError' })],
    [`GET ${BASE}/a/events`]: { status: 'failed', cursor: 'x', events: [], more: false },
  })
  choose(/^python a.py/)
  expect(await screen.findByRole('alert')).toHaveTextContent(/Nothing in this run.*SyntaxError/)
})

it('starts nothing before the person trusts the project, and shows why a recording was refused', async () => {
  const server = await open({ [`POST ${BASE}`]: new Refusal(400, 'The command must start with python.') })
  choose('Record a run…')
  const dialog = within(screen.getByRole('dialog', { name: 'Record a run' }))
  fireEvent.change(dialog.getByRole('textbox', { name: /Command/ }), { target: { value: 'ls' } })
  const start = dialog.getByRole('button', { name: 'Run and record' })
  await waitFor(() => expect(server.asked('GET /imports/imp_test')).toHaveLength(1))
  expect(start).toBeDisabled()
  fireEvent.click(start)
  fireEvent.click(dialog.getByRole('checkbox', { name: /I trust this project/ }))
  await waitFor(() => expect(start).toBeEnabled())
  expect(server.asked(`POST ${BASE}`)).toHaveLength(0)
  fireEvent.click(start)
  expect(await dialog.findByRole('alert')).toHaveTextContent('The command must start with python.')
  expect(server.asked(`POST ${BASE}`)[0].body).toEqual({ command: 'ls', confirm_runs_code: true, timeout_s: 60, previews: false, env_names: [] })
  expect(start).toBeEnabled()
})
