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

/** Nodes that belong together inside a ball. It shows when the ball is looked at from near. */
export interface SceneGroup {
  ball: number
  x: number
  y: number
  z: number
  radius: number
  label: string
  detail: string
}

export interface SceneData {
  nodes: Float32Array
  sizes: Float32Array
  /** Index of each node's ball, -1 for none. */
  ballOf: Int16Array
  balls: SceneBall[]
  groups: SceneGroup[]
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

/** The middle of something on the canvas and half its size, in pixels. */
export interface SceneSpot {
  x: number
  y: number
  rx: number
  ry: number
}

export interface SceneView {
  width: number
  height: number
  /** One for each ball. */
  spots: SceneSpot[]
  spotOf: (node: number) => SceneSpot | null
  moving: boolean
}

export type Pick = { kind: 'node' | 'ball' | 'group'; index: number } | null

export interface SceneEvents {
  onHover: (pick: Pick) => void
  onSelect: (pick: Pick) => void
  onOpen: (pick: Pick) => void
  /** Called before each frame while the scene is awake: signals to show, and whether to keep going. */
  onFrame: (now: number) => { signals: SceneSignals | null; busy: boolean }
  /** Called after each frame with where things are now. The same object every time: read it, do not keep it. */
  onView: (view: SceneView) => void
}
