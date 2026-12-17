/** The things that are drawn, each in one draw call: shells, links, bodies, halos and pulses. */
import {
  AdditiveBlending, BufferAttribute, BufferGeometry, DynamicDrawUsage, IcosahedronGeometry, InstancedBufferAttribute,
  InstancedMesh, LineSegments, Matrix4, NormalBlending, Points, ShaderMaterial, Vector3, type IUniform,
} from 'three'
import { DANGER, SIGNAL, type Rgb } from '../shared/palette'
import { curveBetween, pointOn } from './curves'
import * as shaders from './shaders'
import type { SceneBall, SceneData, ScenePulse } from './types'

export type Uniforms = Record<string, IUniform>

const HALO = 4.6
const SEGMENTS = 18
const TAIL = 15
const MAX_PULSES = 240

const tintOf = (data: SceneData, node: number): Rgb => data.balls[data.ballOf[node]]?.tint ?? [0.6, 0.6, 0.6]

/** Bodies and halos share their points; only the shader differs. */
export function makeNodes(data: SceneData, uniforms: Uniforms) {
  const count = data.sizes.length
  const geometry = new BufferGeometry()
  const tints = new Float32Array(count * 3)
  for (let i = 0; i < count; i++) tints.set(tintOf(data, i), i * 3)
  geometry.setAttribute('position', new BufferAttribute(data.nodes, 3))
  geometry.setAttribute('aSize', new BufferAttribute(data.sizes, 1))
  geometry.setAttribute('aIndex', new BufferAttribute(Float32Array.from({ length: count }, (_, i) => i), 1))
  geometry.setAttribute('aTint', new BufferAttribute(tints, 3))
  const body = new Points(geometry, new ShaderMaterial({
    vertexShader: shaders.nodeVertex, fragmentShader: shaders.bodyFragment, transparent: true,
    uniforms: { ...uniforms, uMargin: { value: 1 } },
  }))
  const halo = new Points(geometry, new ShaderMaterial({
    vertexShader: shaders.nodeVertex, fragmentShader: shaders.haloFragment, transparent: true, depthWrite: false,
    blending: AdditiveBlending, uniforms: { ...uniforms, uMargin: { value: HALO } },
  }))
  body.renderOrder = 2
  halo.renderOrder = 3
  return [body, halo]
}

export function makeLinks(data: SceneData, uniforms: Uniforms) {
  const count = data.from.length
  const points = SEGMENTS + 1
  const position = new Float32Array(count * points * 3)
  const tint = new Float32Array(count * points * 3)
  const along = new Float32Array(count * points)
  const index = new Float32Array(count * points)
  const order = new Uint32Array(count * SEGMENTS * 2)
  for (let link = 0; link < count; link++) {
    const curve = curveBetween(data, data.from[link], data.to[link])
    const [a, b] = [tintOf(data, data.from[link]), tintOf(data, data.to[link])]
    for (let p = 0; p < points; p++) {
      const at = link * points + p
      const t = p / SEGMENTS
      pointOn(curve, 0, t, position, at * 3)
      for (let k = 0; k < 3; k++) tint[at * 3 + k] = a[k] + (b[k] - a[k]) * t
      along[at] = t
      index[at] = link
      if (p < SEGMENTS) order.set([at, at + 1], (link * SEGMENTS + p) * 2)
    }
  }
  const geometry = new BufferGeometry()
  geometry.setAttribute('position', new BufferAttribute(position, 3))
  geometry.setAttribute('aTint', new BufferAttribute(tint, 3))
  geometry.setAttribute('aAlong', new BufferAttribute(along, 1))
  geometry.setAttribute('aIndex', new BufferAttribute(index, 1))
  geometry.setIndex(new BufferAttribute(order, 1))
  const lines = new LineSegments(geometry, new ShaderMaterial({
    vertexShader: shaders.linkVertex, fragmentShader: shaders.linkFragment, transparent: true, depthWrite: false,
    blending: NormalBlending, uniforms,
  }))
  lines.renderOrder = 1
  return lines
}

export class Shells {
  readonly mesh: InstancedMesh
  private readonly shell: InstancedBufferAttribute

  constructor(balls: Array<Pick<SceneBall, 'x' | 'y' | 'z' | 'radius' | 'tint'>>, uniforms: Uniforms, detail = 12) {
    const geometry = new IcosahedronGeometry(1, detail)
    const tints = new Float32Array(balls.length * 3)
    balls.forEach((ball, i) => tints.set(ball.tint, i * 3))
    this.shell = new InstancedBufferAttribute(new Float32Array(balls.length * 2), 2)
    geometry.setAttribute('aTint', new InstancedBufferAttribute(tints, 3))
    geometry.setAttribute('aShell', this.shell)
    this.mesh = new InstancedMesh(geometry, new ShaderMaterial({
      vertexShader: shaders.shellVertex, fragmentShader: shaders.shellFragment, transparent: true, depthWrite: false, uniforms,
    }), Math.max(1, balls.length))
    this.mesh.count = balls.length
    const matrix = new Matrix4()
    balls.forEach((ball, i) => {
      matrix.makeScale(ball.radius, ball.radius, ball.radius)
      this.mesh.setMatrixAt(i, matrix.setPosition(ball.x, ball.y, ball.z))
    })
    this.mesh.frustumCulled = false
  }

  /** `visible` and `warm` (a signal inside) per ball, 0 to 1. */
  set(ball: number, visible: number, warm: number) {
    this.shell.setXY(ball, visible, warm)
    this.shell.needsUpdate = true
  }
}

/** Signals under way: a bright head with a tail that thins out behind it. */
export class Pulses {
  readonly points: Points
  private readonly position = new Float32Array(MAX_PULSES * TAIL * 3)
  private readonly size = new Float32Array(MAX_PULSES * TAIL)
  private readonly alpha = new Float32Array(MAX_PULSES * TAIL)
  private readonly tint = new Float32Array(MAX_PULSES * TAIL * 3)
  private readonly geometry = new BufferGeometry()
  private readonly data: SceneData

  constructor(data: SceneData, uniforms: Uniforms) {
    this.data = data
    const add = (name: string, array: Float32Array, size: number) =>
      this.geometry.setAttribute(name, new BufferAttribute(array, size).setUsage(DynamicDrawUsage))
    add('position', this.position, 3)
    add('aSize', this.size, 1)
    add('aAlpha', this.alpha, 1)
    add('aTint', this.tint, 3)
    this.geometry.setDrawRange(0, 0)
    this.points = new Points(this.geometry, new ShaderMaterial({
      vertexShader: shaders.pulseVertex, fragmentShader: shaders.pulseFragment, transparent: true, depthWrite: false,
      depthTest: false, blending: AdditiveBlending, uniforms,
    }))
    this.points.frustumCulled = false
    this.points.renderOrder = 4
  }

  set(pulses: ScenePulse[]) {
    const count = Math.min(pulses.length, MAX_PULSES)
    for (let i = 0; i < count; i++) {
      const pulse = pulses[i]
      const curve = curveBetween(this.data, pulse.from, pulse.to)
      const head = ease(pulse.along)
      const tint = pulse.kind === 'error' ? DANGER : SIGNAL
      for (let k = 0; k < TAIL; k++) {
        const at = i * TAIL + k
        const t = head - k * 0.017
        pointOn(curve, 0, Math.max(0, t), this.position, at * 3)
        const left = 1 - k / TAIL
        this.size[at] = (k === 0 ? 4.2 : 2.5 * left + 0.5) * (0.6 + 0.4 * pulse.strength)
        this.alpha[at] = t < 0 ? 0 : (k === 0 ? 1 : 0.42 * left * left) * pulse.strength
        this.tint.set(tint, at * 3)
      }
    }
    this.geometry.setDrawRange(0, count * TAIL)
    for (const attribute of Object.values(this.geometry.attributes)) (attribute as BufferAttribute).needsUpdate = true
  }
}

const ease = (t: number) => (t < 0.5 ? 2 * t * t : 1 - (-2 * t + 2) ** 2 / 2)

export const centerOf = (data: SceneData, node: number) => new Vector3().fromArray(data.nodes, node * 3)
