import { Vector3 } from 'three'
import { expect, it } from 'vitest'
import { CameraRig } from './camera'

const rig = () => {
  const made = new CameraRig(document.createElement('div'), () => {})
  made.resize(1000, 800)
  made.look(new Vector3(0, 0, 0), 100, { now: 0, instant: true, reset: true })
  return made
}
const from = (r: CameraRig) => r.camera.position.clone().sub(r.controls.target)

it('turns back to the first view around the map, never through it', () => {
  const r = rig()
  const first = r.camera.position.clone()
  const far = from(r).length()
  for (let i = 0; i < 10; i++) r.turn(Math.PI / 10, 0.02) // now we look from behind
  expect(from(r).normalize().dot(first.clone().normalize())).toBeLessThan(-0.5)
  r.look(new Vector3(0, 0, 0), 100, { now: 0, reset: true })
  let nearest = Infinity
  let now = 0
  while (r.update((now += 16)) && now < 5000) nearest = Math.min(nearest, from(r).length())
  expect(nearest).toBeGreaterThan(far * 0.98)
  expect(r.camera.position.distanceTo(first)).toBeLessThan(far * 0.01)
})

it('goes the short way around', () => {
  const r = rig()
  r.turn(0.4, 0)
  r.look(new Vector3(0, 0, 0), 100, { now: 0, reset: true })
  const widest = { angle: 0 }
  const first = new Vector3(0.24, 0.36, 1).normalize()
  for (let now = 16; now < 3000 && r.update(now); now += 16) widest.angle = Math.max(widest.angle, from(r).angleTo(first))
  expect(widest.angle).toBeLessThan(0.42)
})
