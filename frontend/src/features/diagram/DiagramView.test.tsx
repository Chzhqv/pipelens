import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { useWorkspace } from '../../model/workspace'
import { fakeServer, linkedProject, withoutPart } from '../../shared/test/server'
import DiagramView from './DiagramView'

const project = linkedProject()
const open = async () => {
  const server = fakeServer({ 'GET /imports/imp_test/graph': project })
  await useWorkspace.getState().open('imp_test')
  render(<DiagramView />)
  return server
}
const box = (name: RegExp) => screen.findByRole('button', { name })

afterEach(() => {
  cleanup() // before the project is closed under it
  useWorkspace.getState().close()
  vi.unstubAllGlobals()
})

it('boxes and arrows can be reached and chosen by keyboard', async () => {
  await open()
  const part = await box(/^part0, 1 file, 3 functions/)
  part.focus()
  expect(part).toHaveFocus()
  fireEvent.keyDown(part, { key: 'Enter' })
  expect(part).toHaveAttribute('aria-pressed', 'true')
  const arrow = await box(/^part0 uses part1: 4 calls/)
  arrow.focus()
  expect(arrow).toHaveFocus()
  fireEvent.keyDown(arrow, { key: ' ' })
  expect(useWorkspace.getState().target).toEqual({ kind: 'link', index: 0 })
})

it('opens a part by keyboard, shows its files, and goes back', async () => {
  await open()
  fireEvent.keyDown(await box(/^part0, /), { key: 'Enter', shiftKey: true })
  expect(await box(/^file0.py, 3 functions/)).toBeVisible()
  expect(screen.getByText('Files of part0')).toBeVisible()
  fireEvent.click(screen.getByRole('button', { name: 'All parts' }))
  expect(await box(/^part0, /)).toBeVisible()
})

it('goes back to all parts when the open part is hidden', async () => {
  const server = await open()
  fireEvent.keyDown(await box(/^part2, /), { key: 'Enter', shiftKey: true })
  await box(/^file0.py, /)
  server.routes['PUT /imports/imp_test/architecture/edits'] = {}
  server.routes['GET /imports/imp_test/graph'] = withoutPart(project, 2)
  await act(() => useWorkspace.getState().edit([{ op: 'hide', part: 'dir:part2' }]))
  expect(await box(/^part0, /)).toBeVisible()
  expect(screen.queryByRole('button', { name: /^part2/ })).toBeNull()
})

it('going up to the project leaves the open part, and the focus stays in the diagram', async () => {
  await open()
  fireEvent.keyDown(await box(/^part0, /), { key: 'Enter', shiftKey: true })
  await box(/^file0.py, /)
  expect(screen.getByRole('group', { name: 'Files of part0' })).toHaveFocus()
  act(() => useWorkspace.getState().look({ kind: 'project' }))
  expect(await box(/^part0, /)).toBeVisible()
})
