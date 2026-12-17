/**
 * What is lit at a moment of a run, like a nervous system: a call travels along its link as a pulse, the function it
 * reaches fires and fades, stays half lit while it is on the stack, and keeps a faint glow after it has ended.
 * Everything follows from the script and the time, so jumping back and forth shows the same as playing.
 */
import type { RunScript, RunStep } from './script'

export interface Pulse {
  from: number
  to: number
  /** How far along, 0 to 1. */
  along: number
  strength: number
  kind: 'call' | 'return' | 'error'
}

export interface Signals {
  /** 0 to 1 per function. */
  energy: Float32Array
  /** 0 to 1 per link: the warmth a signal leaves behind. */
  heat: Float32Array
  pulses: Pulse[]
  /** Functions on the stack now, outermost first. */
  stack: number[]
  /** Number of the last step that has happened, -1 before the first. */
  step: number
}

const RETURN_MS = 520
const FADE_MS = 520
const COOL_MS = 1100
const HELD = 0.46
const VISITED = 0.13
const USED_LINK = 0.16
const MAX_PULSES = 220

export class SignalPlayer {
  readonly signals: Signals
  private script: RunScript
  private readonly fired: Float64Array
  private readonly used: Float64Array
  private readonly open: Uint16Array
  private readonly seen: Uint8Array
  private next = 0
  private time = 0

  constructor(script: RunScript, functions: number, links: number) {
    this.script = script
    this.fired = new Float64Array(functions).fill(-1e9)
    this.used = new Float64Array(links).fill(-1)
    this.open = new Uint16Array(functions)
    this.seen = new Uint8Array(functions)
    this.signals = { energy: new Float32Array(functions), heat: new Float32Array(links), pulses: [], stack: [], step: -1 }
  }

  /** A live run grows: the new script starts with the same steps. */
  extend(script: RunScript) {
    this.script = script
    const at = this.time
    this.reset()
    this.at(at)
  }

  private reset() {
    this.fired.fill(-1e9)
    this.used.fill(-1)
    this.open.fill(0)
    this.seen.fill(0)
    this.next = 0
    this.time = 0
    this.signals.stack.length = 0
    this.signals.step = -1
  }

  private apply(step: RunStep) {
    const { node } = step
    if (step.kind === 'call') {
      this.fired[node] = step.at
      if (step.link >= 0) this.used[step.link] = step.at
      this.open[node] += 1
      this.seen[node] = 1
      this.signals.stack.length = Math.min(this.signals.stack.length, step.depth)
      this.signals.stack.push(node)
    } else if (step.kind === 'outside') {
      this.fired[node] = step.at
    } else {
      if (this.open[node] > 0) this.open[node] -= 1
      this.signals.stack.length = Math.min(this.signals.stack.length, step.depth)
    }
  }

  /** What is lit at `time` (stage milliseconds). */
  at(time: number): Signals {
    const { steps } = this.script
    if (time < this.time) this.reset()
    this.time = time
    while (this.next < steps.length && steps[this.next].at <= time) this.apply(steps[this.next++])
    this.signals.step = this.next - 1
    const { energy, heat } = this.signals
    for (let f = 0; f < energy.length; f++) {
      const rest = this.open[f] > 0 ? HELD : this.seen[f] ? VISITED : 0
      energy[f] = rest + (1 - rest) * Math.exp(-(time - this.fired[f]) / FADE_MS)
    }
    for (let i = 0; i < heat.length; i++) {
      heat[i] = this.used[i] < 0 ? 0 : USED_LINK + (1 - USED_LINK) * Math.exp(-(time - this.used[i]) / COOL_MS)
    }
    this.travel(time)
    return this.signals
  }

  /** The pulses on their way: a call arrives exactly when its function fires; a return leaves when it ended. */
  private travel(time: number) {
    const { steps } = this.script
    const { pulses } = this.signals
    pulses.length = 0
    for (let i = this.next; i < steps.length && steps[i].at - RETURN_MS * 1.1 <= time && pulses.length < MAX_PULSES; i++) {
      const step = steps[i]
      if (step.kind !== 'call' || step.from < 0 || step.from === step.node || step.leaves > time) continue
      pulses.push({ from: step.from, to: step.node, along: (time - step.leaves) / (step.at - step.leaves), strength: 1, kind: 'call' })
    }
    for (let i = this.next - 1; i >= 0 && steps[i].at + RETURN_MS > time && pulses.length < MAX_PULSES; i--) {
      const step = steps[i]
      if ((step.kind !== 'return' && step.kind !== 'error') || step.from < 0 || step.from === step.node) continue
      const failed = step.kind === 'error'
      pulses.push({ from: step.node, to: step.from, along: (time - step.at) / RETURN_MS, strength: failed ? 0.9 : 0.32, kind: step.kind })
    }
  }
}
