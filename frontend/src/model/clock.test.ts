import { beforeEach, expect, it, vi } from 'vitest'
import { RunClock } from './clock'

beforeEach(() => void vi.stubGlobal('requestAnimationFrame', vi.fn(() => 1)))

const playing = (duration = 1000) => {
  const clock = new RunClock()
  clock.load(duration)
  clock.play()
  clock.tick(100)
  return clock
}

it('follows the frames at the chosen speed and stops at the end', () => {
  const clock = playing()
  clock.speed = 2
  clock.tick(150)
  expect(clock.time).toBe(100)
  for (let now = 200; now < 2000; now += 50) clock.tick(now)
  expect([clock.time, clock.playing]).toEqual([1000, false])
})

it('does not jump ahead after the tab was hidden', () => {
  const clock = playing(60_000)
  clock.tick(30_000)
  expect(clock.time).toBe(100)
})

it('starts again from the beginning after the end, and goes on from the end when the run grew', () => {
  const clock = playing()
  clock.seek(1000)
  clock.play()
  expect(clock.time).toBe(0)
  clock.seek(1000)
  clock.grow(2000)
  clock.play()
  expect(clock.time).toBe(1000)
})

it('seeks only inside the run, and tells everybody', () => {
  const clock = playing()
  const heard = vi.fn()
  const stop = clock.subscribe(heard)
  clock.seek(-5)
  clock.seek(9999)
  expect(heard.mock.calls.map(([time]) => time)).toEqual([0, 1000])
  stop()
  clock.seek(5)
  expect(heard).toHaveBeenCalledTimes(2)
})

it('hurries after a live run when it is far behind, and not when it is close', () => {
  const clock = playing(24_000)
  clock.live = true
  clock.tick(150)
  expect(clock.time).toBe(2000)
  clock.seek(23_600)
  clock.tick(200)
  expect(clock.time).toBe(23_650)
})
