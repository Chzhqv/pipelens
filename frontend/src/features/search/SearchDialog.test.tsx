import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { useWorkspace } from '../../model/workspace'
import { fakeServer, linkedProject, overlays } from '../../shared/test/server'
import { SearchDialog } from './SearchDialog'

const help = vi.fn()
const closed = vi.fn()
const field = () => screen.getByRole('combobox')
const chosen = () => screen.getByRole('option', { selected: true })

beforeEach(async () => {
  overlays()
  fakeServer({ 'GET /imports/imp_test/graph': linkedProject() })
  await useWorkspace.getState().open('imp_test')
  render(<SearchDialog commands={[{ name: 'Keyboard shortcuts', keys: '?', act: help }]} onClose={closed} />)
})
afterEach(() => {
  cleanup() // before the project is closed under it
  useWorkspace.getState().close()
  vi.unstubAllGlobals()
  vi.clearAllMocks()
})

it('offers the commands before anything is typed', () => {
  expect(field()).toHaveFocus()
  fireEvent.keyDown(field(), { key: 'Enter' })
  expect([help.mock.calls.length, closed.mock.calls.length]).toEqual([1, 1])
})

it('goes round the list with the arrows, tells which one is chosen, and opens it with Enter', async () => {
  fireEvent.change(field(), { target: { value: 'p1_f' } })
  await waitFor(() => expect(screen.getAllByRole('option')).toHaveLength(2))
  expect(chosen()).toHaveTextContent('p1_f0')
  fireEvent.keyDown(field(), { key: 'ArrowUp' })
  expect(chosen()).toHaveTextContent('p1_f1')
  expect(field()).toHaveAttribute('aria-activedescendant', chosen().id)
  fireEvent.keyDown(field(), { key: 'ArrowDown' })
  expect(chosen()).toHaveTextContent('p1_f0')
  fireEvent.keyDown(field(), { key: 'Enter' })
  expect(useWorkspace.getState().target).toEqual({ kind: 'function', index: 3 })
  expect(closed).toHaveBeenCalledOnce()
})

it('finds parts and files too, and says when there is nothing', async () => {
  fireEvent.change(field(), { target: { value: 'part2' } })
  expect(await screen.findByRole('option', { name: /^part2 ?part$/ })).toBeVisible()
  expect(screen.getByRole('option', { name: /^file0.py ?part2/ })).toBeVisible()
  fireEvent.change(field(), { target: { value: 'nowhere' } })
  expect(await screen.findByText('Nothing is called “nowhere”.')).toBeVisible()
})
