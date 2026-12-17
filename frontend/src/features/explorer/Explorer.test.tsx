import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { useWorkspace } from '../../model/workspace'
import { fakeServer, linkedProject, withoutPart } from '../../shared/test/server'
import { Explorer } from './Explorer'

const open = async (project = linkedProject()) => {
  const server = fakeServer({
    'GET /imports/imp_test/graph': project,
    'GET /imports/imp_test/source': { file: '', start: 1, end: 2, lines: ['def made_up():', '    return 1'] },
  })
  await useWorkspace.getState().open('imp_test')
  return server
}
const tree = () => screen.getByRole('tree')
const press = (...keys: string[]) => keys.forEach((key) => fireEvent.keyDown(tree(), { key }))
/** The row the keyboard is on, as a screen reader finds it. */
const current = () => document.getElementById(tree().getAttribute('aria-activedescendant') ?? '')?.querySelector('.tree-name')?.textContent
const row = (name: string) => screen.getByRole('treeitem', { name: new RegExp(`^${name}`) })

afterEach(() => {
  cleanup() // before the project is closed under it
  useWorkspace.getState().close()
  vi.unstubAllGlobals()
})

it('is a tree for a screen reader: levels, what is open, and the place among the neighbours', async () => {
  await open()
  render(<Explorer />)
  expect(screen.getAllByRole('treeitem')).toHaveLength(3)
  expect(row('part1')).toHaveAttribute('aria-expanded', 'false')
  fireEvent.click(row('part1'))
  expect(row('part1')).toHaveAttribute('aria-expanded', 'true')
  expect(row('part1')).toHaveAttribute('aria-selected', 'true')
  expect([row('part1').ariaLevel, row('part1').getAttribute('aria-posinset'), row('part1').getAttribute('aria-setsize')].slice(1)).toEqual(['2', '3'])
  expect(row('file0.py')).toHaveAttribute('aria-level', '2')
  expect(row('file0.py')).toHaveAttribute('aria-setsize', '1')
})

it('works by keyboard alone', async () => {
  await open()
  render(<Explorer />)
  press('ArrowDown')
  expect(current()).toBe('part0')
  press('ArrowRight', 'ArrowRight')
  expect(current()).toBe('file0.py')
  press('ArrowRight', 'ArrowRight', 'ArrowDown')
  expect(current()).toBe('p0_f1')
  press('Enter')
  expect(row('p0_f1')).toHaveAttribute('aria-selected', 'true')
  press('ArrowLeft')
  expect(current()).toBe('file0.py')
  press('ArrowLeft')
  expect(row('file0.py')).toHaveAttribute('aria-expanded', 'false')
  press('End')
  expect(current()).toBe('part2')
  press('ArrowLeft')
  expect(current()).toBe('part2')
  press('Home', 'ArrowUp')
  expect(current()).toBe('part0')
})

it('finds files and functions by name, and goes to them from the field', async () => {
  await open()
  render(<Explorer />)
  const field = screen.getByRole('searchbox')
  fireEvent.change(field, { target: { value: 'p1_f' } })
  await waitFor(() => expect(screen.getAllByRole('treeitem')).toHaveLength(2))
  fireEvent.keyDown(field, { key: 'ArrowDown' })
  expect(tree()).toHaveFocus()
  expect(current()).toBe('p1_f0')
  press('ArrowDown', 'Enter')
  expect(row('p1_f1')).toHaveAttribute('aria-selected', 'true')
  fireEvent.change(field, { target: { value: 'p2_f1' } })
  await waitFor(() => expect(screen.getAllByRole('treeitem')).toHaveLength(1))
  fireEvent.keyDown(field, { key: 'Enter' })
  expect(row('p2_f1')).toHaveAttribute('aria-selected', 'true')
  fireEvent.change(field, { target: { value: 'nowhere' } })
  expect(await screen.findByText('Nothing is called “nowhere”.')).toBeVisible()
})

it('opens the way to what was chosen elsewhere', async () => {
  await open()
  render(<Explorer />)
  act(() => useWorkspace.getState().look({ kind: 'function', index: 4 }))
  expect(row('p1_f1')).toHaveAttribute('aria-selected', 'true')
  expect(current()).toBe('p1_f1')
  expect(row('part0')).toHaveAttribute('aria-expanded', 'false')
})

it('keeps the open parts open when another part is hidden', async () => {
  const project = linkedProject()
  const server = await open(project)
  render(<Explorer />)
  fireEvent.click(row('part1'))
  server.routes['PUT /imports/imp_test/architecture/edits'] = {}
  server.routes['GET /imports/imp_test/graph'] = withoutPart(project, 0)
  await act(() => useWorkspace.getState().edit([{ op: 'hide', part: 'dir:part0' }]))
  expect(screen.queryByRole('treeitem', { name: /^part0/ })).toBeNull()
  expect(row('part1')).toHaveAttribute('aria-expanded', 'true')
  expect(row('part2')).toHaveAttribute('aria-expanded', 'false')
})

it('draws only the rows in view, also with 400 files in one part', async () => {
  const project = linkedProject([400])
  project.files = Array.from({ length: 400 }, (_, i) => ({ path: `part0/${'x'.repeat(120)}${i}.py`, part: 0, language: 'python' }))
  project.functions.forEach((f, i) => (f.file = i))
  await open(project)
  render(<Explorer />)
  press('ArrowDown', 'ArrowRight')
  expect(screen.getAllByRole('treeitem').length).toBeLessThan(60)
  expect(screen.getAllByRole('treeitem')[1]).toHaveAttribute('aria-setsize', '400')
})
