import { expect, it, vi } from 'vitest'
import { ApiError, patiently } from './client'

const failing = (status: number, times: number) => {
  let left = times
  return vi.fn(async () => {
    if (left-- > 0) throw new ApiError('no', status, null)
    return 'answer'
  })
}

it('asks again when the server does not answer for a moment', async () => {
  const ask = failing(0, 2)
  await expect(patiently(ask, 4, 1)).resolves.toBe('answer')
  expect(ask).toHaveBeenCalledTimes(3)
})

it('gives up after a few times, and takes a refusal as the answer at once', async () => {
  const [down, refused] = [failing(503, 99), failing(404, 99)]
  await expect(patiently(down, 3, 1)).rejects.toThrow('no')
  await expect(patiently(refused, 3, 1)).rejects.toThrow('no')
  expect([down.mock.calls.length, refused.mock.calls.length]).toEqual([3, 1])
})
