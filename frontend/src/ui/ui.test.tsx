import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { ConfirmButton } from './ConfirmButton'
import { Guard } from './Guard'
import { SINGLE_KEYS, useKeys } from './hooks'

afterEach(() => localStorage.clear())

it('a fault in one area leaves the rest of the page, and can be tried again', () => {
  vi.spyOn(console, 'error').mockImplementation(() => undefined) // React reports the fault too
  let broken = true
  const Part = () => {
    if (broken) throw new Error('fault')
    return <p>the part</p>
  }
  render(<><p>the rest</p><Guard area="This view"><Part /></Guard></>)
  expect(screen.getByText('the rest')).toBeVisible()
  expect(screen.getByRole('alert')).toHaveTextContent('This view ran into a fault')
  broken = false
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
  expect(screen.getByText('the part')).toBeVisible()
  vi.restoreAllMocks()
})

it('asks before it does what cannot be taken back, and forgets the question when left', () => {
  const act = vi.fn()
  render(<ConfirmButton name="Delete" question="Delete it?" onConfirm={act} />)
  fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
  fireEvent.blur(screen.getByRole('button', { name: 'Delete it?' }))
  expect(act).not.toHaveBeenCalled()
  fireEvent.click(screen.getByRole('button', { name: 'Delete' }))
  fireEvent.click(screen.getByRole('button', { name: 'Delete it?' }))
  expect(act).toHaveBeenCalledOnce()
})

it('single keys can be turned off; Escape and Ctrl keys stay', () => {
  const [one, search, up] = [vi.fn(), vi.fn(), vi.fn()]
  const Page = () => {
    useKeys({ '1': one, 'mod+k': search, Escape: up })
    return null
  }
  render(<Page />)
  fireEvent.keyDown(window, { key: '1' })
  localStorage.setItem(`pipelens.${SINGLE_KEYS}`, '0')
  fireEvent.keyDown(window, { key: '1' })
  fireEvent.keyDown(window, { key: 'k', ctrlKey: true })
  fireEvent.keyDown(window, { key: 'Escape' })
  expect([one, search, up].map((f) => f.mock.calls.length)).toEqual([1, 1, 1])
})
