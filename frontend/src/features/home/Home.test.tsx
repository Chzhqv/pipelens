import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import type { ImportSummary } from '../../shared/api/graph'
import { fakeServer, later, Refusal } from '../../shared/test/server'
import { Home } from './Home'

const item = (id: string, more: Partial<ImportSummary> = {}): ImportSummary => ({
  id, name: id, source: `/code/${id}`, status: 'done', created_at: null, error: null, has_graph: true, functions: 12, files: 1, languages: ['python'], recordings: 0, ...more,
})
const field = () => screen.getByRole('textbox', { name: 'Folder or git address' })
const addProject = (source: string) => {
  fireEvent.change(field(), { target: { value: source } })
  fireEvent.click(screen.getByRole('button', { name: 'Import' }))
}

beforeEach(() => void (location.hash = ''))
afterEach(() => void vi.unstubAllGlobals())

it('lists the projects with what is in them, and each one opens', async () => {
  fakeServer({ 'GET /imports': [item('shop', { recordings: 2 })] })
  render(<Home />)
  const link = await screen.findByRole('link', { name: /shop/ })
  expect(link).toHaveAttribute('href', '#/shop/map')
  expect(link).toHaveTextContent('12 functions · 1 file · Python · 2 recordings')
})

it('says what to do when there is no project, and when the server does not answer', async () => {
  const server = fakeServer({ 'GET /imports': [] })
  const { unmount } = render(<Home />)
  expect(await screen.findByText(/No projects yet/)).toBeVisible()
  unmount()
  server.routes['GET /imports'] = () => Promise.reject(new TypeError('no network'))
  render(<Home />)
  expect(await screen.findByRole('alert')).toHaveTextContent('The pipelens server does not answer')
})

it('imports a folder, shows how far it is, and goes to it', async () => {
  const end = later<{ status: string }>()
  const views: unknown[] = [{ status: 'parsing' }, end.answer]
  const server = fakeServer({ 'GET /imports': [], 'POST /imports': { import_id: 'imp_1' }, 'GET /imports/imp_1': () => views.shift() })
  render(<Home />)
  addProject('  /code/shop ')
  await waitFor(() => expect(screen.getByText('Reading the code')).toHaveAttribute('aria-current', 'step'))
  expect(server.asked('POST /imports').map((a) => a.body)).toEqual([{ path: '/code/shop', include_snippets: false }])
  end.give({ status: 'done' })
  await waitFor(() => expect(location.hash).toBe('#/imp_1/map'))
})

it('sends the Python that recordings should use', async () => {
  const server = fakeServer({ 'GET /imports': [], 'POST /imports': { import_id: 'imp_1' }, 'GET /imports/imp_1': { status: 'done' } })
  render(<Home />)
  fireEvent.change(screen.getByLabelText('Path of the Python to use'), { target: { value: ' /code/shop/python ' } })
  addProject('/code/shop')
  await waitFor(() => expect(location.hash).toBe('#/imp_1/map'))
  expect(server.asked('POST /imports')[0].body).toEqual({ path: '/code/shop', include_snippets: false, python_path: '/code/shop/python' })
})

it('sends a git address as one', async () => {
  const server = fakeServer({ 'GET /imports': [], 'POST /imports': { import_id: 'imp_1' }, 'GET /imports/imp_1': { status: 'done' } })
  render(<Home />)
  addProject('https://example.com/a/b')
  await waitFor(() => expect(location.hash).toBe('#/imp_1/map'))
  expect(server.asked('POST /imports')[0].body).toEqual({ git_url: 'https://example.com/a/b', include_snippets: false })
})

it('imports once when the button is pressed twice', async () => {
  const start = later<{ import_id: string }>()
  const server = fakeServer({ 'GET /imports': [], 'POST /imports': start.answer, 'GET /imports/imp_1': { status: 'done' } })
  render(<Home />)
  addProject('/code/shop')
  fireEvent.submit(field().closest('form')!)
  start.give({ import_id: 'imp_1' })
  await waitFor(() => expect(location.hash).toBe('#/imp_1/map'))
  expect(server.asked('POST /imports')).toHaveLength(1)
})

it('shows why an import failed or was refused, and lets the person try again', async () => {
  const server = fakeServer({ 'GET /imports': [], 'POST /imports': { import_id: 'imp_1' }, 'GET /imports/imp_1': { status: 'failed', error: 'No code was found in this folder.' } })
  render(<Home />)
  addProject('/code/empty')
  expect(await screen.findByRole('alert')).toHaveTextContent('No code was found in this folder.')
  expect(field()).toBeEnabled()
  server.routes['POST /imports'] = new Refusal(400, 'This folder does not exist.')
  addProject('/code/gone')
  await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('This folder does not exist.'))
})

it('offers to import again what has no graph, and puts its folder in the field', async () => {
  fakeServer({ 'GET /imports': [item('old', { has_graph: false }), item('new')] })
  render(<Home />)
  const old = (await screen.findByText(/Imported before the map existed/)).closest('li')!
  expect(within(old).queryByRole('link')).toBeNull()
  expect(screen.getAllByRole('button', { name: 'Import again' })).toHaveLength(1)
  fireEvent.click(within(old).getByRole('button', { name: 'Import again' }))
  expect(field()).toHaveValue('/code/old')
  expect(field()).toHaveFocus()
})

it('follows an import that was started before the page was loaded', async () => {
  const answers = [[item('shop', { status: 'parsing', has_graph: false })], [item('shop')]]
  fakeServer({ 'GET /imports': () => answers.shift() })
  render(<Home />)
  expect(await screen.findByText('Still being read…')).toBeVisible()
  expect(await screen.findByRole('link', { name: /shop/ })).toBeVisible()
})

it('shows the newest import of a project, and the older ones on request', async () => {
  fakeServer({ 'GET /imports': [item('b', { source: '/code/x' }), item('a', { source: '/code/x' })] })
  render(<Home />)
  fireEvent.click(await screen.findByRole('button', { name: 'Show 1 older import' }))
  expect(screen.getAllByRole('link')).toHaveLength(2)
  fireEvent.click(screen.getByRole('button', { name: 'Show only the newest of each' }))
  expect(screen.getAllByRole('link')).toHaveLength(1)
})
