import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import type { Target } from '../../model/target'
import { useWorkspace } from '../../model/workspace'
import { fakeServer, later, linkedProject, Refusal, withoutPart } from '../../shared/test/server'
import { Inspector } from './Inspector'

const open = async (project = linkedProject()) => {
  const server = fakeServer({
    'GET /imports/imp_test/graph': project,
    'GET /imports/imp_test/source': { file: '', start: 1, end: 2, lines: ['def made_up():', '    return 1'] },
  })
  await useWorkspace.getState().open('imp_test')
  return server
}
const look = (target: Target) => act(() => useWorkspace.getState().look(target))
const title = () => screen.getByRole('heading', { level: 2 })
const section = (name: RegExp) => within(screen.getByRole('heading', { level: 3, name }).closest('section')!)
const button = (name: string | RegExp) => screen.getByRole('button', { name })
const EDITS = 'PUT /imports/imp_test/architecture/edits'

afterEach(() => {
  cleanup() // before the project is closed under it
  useWorkspace.getState().close()
  vi.unstubAllGlobals()
})

it('project: says where to start reading, and goes there', async () => {
  await open()
  render(<Inspector />)
  expect(title()).toHaveTextContent('test')
  expect(screen.getByText(/All 14 calls found in the code are understood/)).toBeVisible()
  fireEvent.click(section(/Where it starts/).getByRole('button', { name: /p0_f0/ }))
  expect(title()).toHaveTextContent('p0_f0')
})

it('project: an empty one is said to be empty', async () => {
  await open(linkedProject([]))
  render(<Inspector />)
  expect(screen.getByText('No calls were found in this code.')).toBeVisible()
  expect(screen.queryByRole('heading', { level: 3 })).toBeNull()
})

it('function: callers, calls and the code', async () => {
  await open()
  render(<Inspector />)
  look({ kind: 'function', index: 3 })
  expect(title()).toHaveTextContent('p1_f0')
  expect(section(/Called by/).getAllByRole('button')).toHaveLength(7)
  expect(section(/^Calls/).getAllByRole('button').map((b) => b.textContent)).toEqual([expect.stringContaining('p1_f0'), expect.stringContaining('p1_f1')])
  expect(await screen.findByRole('region', { name: 'part1/file0.py, from line 1' })).toHaveTextContent('def made_up():')
  fireEvent.click(button('file0.py'))
  expect(title()).toHaveTextContent('file0.py')
})

it('function: one without calls, and code that cannot be read any more', async () => {
  const project = linkedProject([1])
  project.calls = { caller: [], callee: [], line: [], confidence: [] }
  const server = await open(project)
  server.routes['GET /imports/imp_test/source'] = new Refusal(404, 'gone')
  render(<Inspector />)
  // Another line than the other tests ask for: an answer is remembered.
  look({ kind: 'function', index: 0 })
  expect(screen.getByText('No calls were found to or from this function.')).toBeVisible()
})

it('link: shows the lines of code that join two parts', async () => {
  await open()
  render(<Inspector />)
  look({ kind: 'link', index: 0 })
  expect(title()).toHaveTextContent('part0 → part1')
  const lines = section(/^Where/).getAllByRole('button')
  expect(lines).toHaveLength(4)
  expect(lines[0]).toHaveTextContent('p0_f0 calls p1_f0')
  fireEvent.click(lines[0])
  expect(title()).toHaveTextContent('p0_f0')
})

it('keeps the keyboard in the panel when the pressed button goes away, and starts a page at its top', async () => {
  await open()
  render(<Inspector />)
  look({ kind: 'part', index: 0 })
  const panel = screen.getByRole('complementary', { name: 'Details' })
  panel.scrollTop = 300
  const next = section(/Most connected/).getByRole('button', { name: /p0_f1/ })
  next.focus()
  fireEvent.click(next)
  expect(title()).toHaveTextContent('p0_f1')
  expect(panel).toHaveFocus()
  expect(panel.scrollTop).toBe(0)
})

it('part: renames and describes it, and keeps the older changes', async () => {
  const project = linkedProject()
  project.architecture.edits = [{ op: 'rename', part: 'dir:part0', name: 'Old' }, { op: 'rename', part: 'dir:part1', name: 'Other' }]
  const server = await open(project)
  render(<Inspector />)
  look({ kind: 'part', index: 0 })
  fireEvent.click(button('Rename or describe'))
  fireEvent.change(screen.getByRole('textbox', { name: 'Name' }), { target: { value: ' Core ' } })
  fireEvent.change(screen.getByRole('textbox', { name: 'Description' }), { target: { value: 'The heart' } })
  server.routes[EDITS] = {}
  const renamed = structuredClone(project)
  renamed.architecture.parts[0].name = 'Core'
  server.routes['GET /imports/imp_test/graph'] = renamed
  fireEvent.click(button('Save'))
  await waitFor(() => expect(title()).toHaveTextContent('Core'))
  expect(server.asked(EDITS).map((a) => a.body)).toEqual([{ edits: [
    { op: 'rename', part: 'dir:part1', name: 'Other' },
    { op: 'rename', part: 'dir:part0', name: 'Core' },
    { op: 'summary', part: 'dir:part0', summary: 'The heart' },
  ] }])
})

it('part: a change that was not saved stays in the form, and one that was given up does not', async () => {
  const server = await open()
  server.routes[EDITS] = new Refusal(500, 'no')
  render(<Inspector />)
  look({ kind: 'part', index: 0 })
  fireEvent.click(button('Rename or describe'))
  fireEvent.change(screen.getByRole('textbox', { name: 'Name' }), { target: { value: 'Core' } })
  fireEvent.click(button('Save'))
  expect(await screen.findByRole('alert')).toHaveTextContent('The change was not saved.')
  expect(screen.getByRole('textbox', { name: 'Name' })).toHaveValue('Core')
  fireEvent.click(button('Cancel'))
  fireEvent.click(button('Rename or describe'))
  expect(screen.getByRole('textbox', { name: 'Name' })).toHaveValue('part0')
})

it('part: hides it, offers it again, and one change waits for the other', async () => {
  const project = linkedProject()
  const server = await open(project)
  const saved = later<unknown>()
  server.routes[EDITS] = saved.answer
  render(<Inspector />)
  look({ kind: 'part', index: 0 })
  fireEvent.click(button('Hide'))
  look({ kind: 'part', index: 1 })
  expect(button('Hide')).toBeDisabled() // else it would be sent without the first change
  server.routes['GET /imports/imp_test/graph'] = withoutPart(project, 0)
  saved.give({})
  await waitFor(() => expect(button('Hide')).toBeEnabled())
  expect(title()).toHaveTextContent('part1') // where the person went meanwhile
  look({ kind: 'project' })
  expect(button('Undo the change')).toBeVisible()
  fireEvent.click(button('Show part0 again'))
  await waitFor(() => expect(server.asked(EDITS)).toHaveLength(2))
  expect(server.asked(EDITS).map((a) => a.body)).toEqual([{ edits: [{ op: 'hide', part: 'dir:part0' }] }, { edits: [] }])
  await waitFor(() => expect(useWorkspace.getState().saving).toBe(false))
})

it('file: lists its functions, and moves to another part', async () => {
  const server = await open()
  server.routes[EDITS] = {}
  render(<Inspector />)
  look({ kind: 'file', index: 0 })
  expect(section(/Functions/).getAllByRole('button')).toHaveLength(3)
  fireEvent.change(screen.getByRole('combobox', { name: /Part/ }), { target: { value: 'dir:part2' } })
  await waitFor(() => expect(server.asked(EDITS).map((a) => a.body)).toEqual([{ edits: [{ op: 'move', path: 'part0/file0.py', to: 'dir:part2' }] }]))
  await waitFor(() => expect(screen.getByRole('combobox', { name: /Part/ })).toBeEnabled())
})
