/** What the engine is given and what it tells back. It knows nothing about projects, React or the network. */
import type { Rgb } from '../shared/palette'

export interface SceneBall {
  x: number
  y: number
  z: number
  radius: number
  tint: Rgb
  label: string
  detail: string
  /** Quiet balls (tests, tooling) have fainter shells and labels. */
  quiet: boolean
}

export interface SceneData {
  nodes: Float32Array
  sizes: Float32Array
  /** Index of each node's ball, -1 for none. */
  ballOf: Int16Array
  balls: SceneBall[]
  from: Int32Array
  to: Int32Array
  nameOf: (node: number) => string
}

export interface SceneFocus {
  nodes: Float32Array
  links: Float32Array
  named: number[]
  /** Node with a ring around it, or -1. */
  selected: number
  /** Visibility of each ball's shell and name, 0 to 1. */
  balls: Float32Array
}

export interface ScenePulse {
  from: number
  to: number
  along: number
  strength: number
  kind: 'call' | 'return' | 'error'
}

export interface SceneSignals {
  energy: Float32Array
  heat: Float32Array
  pulses: ScenePulse[]
}

export type Pick = { kind: 'node' | 'ball'; index: number } | null

export interface SceneEvents {
  onHover: (pick: Pick) => void
  onSelect: (pick: Pick) => void
  onOpen: (pick: Pick) => void
  /** Called before each frame while the scene is awake: signals to show, and whether to keep going. */
  onFrame: (now: number) => { signals: SceneSignals | null; busy: boolean }
}
