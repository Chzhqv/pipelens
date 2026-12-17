import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { useWorkspace } from '../../model/workspace'
import { fakeServer, linkedProject } from '../../shared/test/server'
import OverviewView from './OverviewView'

const open = async (sizes?: number[]) => {
  fakeServer({ 'GET /imports/imp_test/graph': linkedProject(sizes) })
  await useWorkspace.getState().open('imp_test')
  render(<OverviewView />)
}
const target = () => useWorkspace.getState().target

afterEach(() => {
  cleanup() // before the project is closed under it
  useWorkspace.getState().close()
  vi.unstubAllGlobals()
})

it('shows who calls whom as a table, and a cell that says what it is leads to the link', async () => {
  await open()
  expect(screen.getAllByRole('columnheader')).toHaveLength(3)
  const cell = screen.getByRole('button', { name: 'part0 calls part1: 4 calls' })
  expect(cell).toHaveTextContent('4')
  cell.focus()
  expect(cell).toHaveFocus()
  fireEvent.click(cell)
  expect(target()).toEqual({ kind: 'link', index: 0 })
})

it('the bars lead to the parts and functions they stand for', async () => {
  await open()
  fireEvent.click(screen.getByRole('button', { name: /^part0 ?3$/ }))
  expect(target()).toEqual({ kind: 'part', index: 0 })
  fireEvent.click(screen.getByRole('button', { name: /^p1_f0 ?7$/ }))
  expect(target()).toEqual({ kind: 'function', index: 3 })
})

it('holds up with no code at all, and with a single function', async () => {
  await open([])
  expect(screen.getByText('0 calls are written in 0 files.')).toBeVisible()
})

it('a single function', async () => {
  await open([1])
  expect(screen.getAllByRole('button', { name: /^p0_f0/ })).toHaveLength(2)
})
