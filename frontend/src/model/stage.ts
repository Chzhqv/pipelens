/**
 * What the stage shows and where it is on the screen. The 3D map and the diagram report it; whatever lies over them,
 * such as the code windows, reads it. So neither knows the other, and a new view gets the windows by reporting too.
 */
import { create } from 'zustand'
import type { Target } from './target'

/** The middle of something and half its size, in pixels from the stage's top left corner. */
export interface Spot {
  x: number
  y: number
  rx: number
  ry: number
}

/** What is there. It changes when another project, part or view is opened. */
export interface StagePlan {
  /** The balls of the map, or the boxes of the diagram. `quiet`: tests, tooling, and what is only there for context. `docked`: it has room for its window inside. */
  boxes: Array<{ target: Target; quiet: boolean; docked?: boolean }>
  /** The box of each function, -1 for none. */
  boxOf: ArrayLike<number>
}

/** Where it is. It changes with every frame of a movement, so it stays outside React. */
export interface StageView {
  width: number
  height: number
  /** One for each box of the plan. */
  spots: Spot[]
  spotOf: (f: number) => Spot | null
  /** How large a docked window is drawn. 1 when left out. */
  zoom?: number
  moving: boolean
}

export interface Rect {
  x: number
  y: number
  width: number
  height: number
}

/** What lies over the stage: names make room for it, and a box that has its name there needs no second one. */
export interface Cover {
  rects: Rect[]
  named: number[]
}

const KEPT = 'pipelens.windows'
const wanted = () => {
  try {
    return localStorage.getItem(KEPT) !== '0'
  } catch {
    return true
  }
}

/** `windows`: the person wants them. The diagram keeps room for them. */
export const useStage = create<{ plan: StagePlan | null; windows: boolean }>(() => ({ plan: null, windows: wanted() }))

export function toggleWindows() {
  const windows = !useStage.getState().windows
  useStage.setState({ windows })
  try {
    localStorage.setItem(KEPT, windows ? '1' : '0')
  } catch {
    // Storage is off: the choice holds until the page is closed.
  }
}

/** Passes a value on to whoever listens, and keeps the last one for those who come later. */
class Channel<T> {
  last: T
  private readonly listeners = new Set<(value: T) => void>()

  constructor(first: T) {
    this.last = first
  }

  tell(value: T) {
    this.last = value
    for (const listener of this.listeners) listener(value)
  }

  listen(listener: (value: T) => void): () => void {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }
}

export const stageView = new Channel<StageView | null>(null)
export const stageCover = new Channel<Cover>({ rects: [], named: [] })

/** A view shows its plan while it is open. Returns what to do when it closes. */
export function setStage(plan: StagePlan): () => void {
  useStage.setState({ plan })
  return () => {
    if (useStage.getState().plan !== plan) return
    useStage.setState({ plan: null })
    stageView.tell(null)
  }
}
