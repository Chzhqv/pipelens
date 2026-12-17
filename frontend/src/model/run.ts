/** The run that is shown: a trace or a recording, its clock and its signals. */
import { create } from 'zustand'
import { ApiError, patiently } from '../shared/api/client'
import { getLiveEvents } from '../shared/api/graph'
import { getTour, getTourStarts } from '../shared/api/imports'
import { deleteRecording, getWholeRecording, listRecordings, stopRecording } from '../shared/api/recordings'
import { isActive } from '../shared/api/recordingTypes'
import type { RecordedEvent, Recording, TourStart } from '../shared/api/types.gen'
import { RunClock } from './clock'
import { type RunScript, scriptOfEvents, scriptOfTour } from './script'
import { SignalPlayer } from './signals'
import { PROJECT, sameTarget, type Target } from './target'
import { useWorkspace } from './workspace'

const LIVE_MS = 300
const MOST_LIVE_EVENTS = 20_000

export const clock = new RunClock()

interface RunState {
  starts: TourStart[]
  recordings: Recording[]
  /** What is loaded: the function a trace starts at, or a recording's id. */
  shown: string | null
  title: string
  script: RunScript | null
  player: SignalPlayer | null
  loading: boolean
  live: boolean
  /** The program is being built first (Rust): nothing has run yet. */
  building: boolean
  error: string | null
  /** Number of the last step shown; follows the clock about ten times a second. */
  step: number
  /** What was looked at when the run started, or by going from call to call. While that is so, the stage follows the run. */
  seenWith: Target
  loadLists: () => Promise<void>
  /** `task`: only that way through the code, and not every one. */
  trace: (start: string, title: string, task?: string) => Promise<void>
  play: (recording: Recording) => Promise<void>
  watch: (recording: Recording) => Promise<void>
  stop: (recording: Recording) => Promise<void>
  remove: (recording: Recording) => Promise<void>
  close: () => void
  reset: () => void
}

const NOTHING = { shown: null, title: '', script: null, player: null, loading: false, live: false, building: false, error: null, step: -1, seenWith: PROJECT }
const NO_STEPS = 'Nothing in this run belongs to a function of the map.'
const wait = (ms: number) => new Promise((done) => setTimeout(done, ms))

function explain(error: unknown, fallback: string): string {
  const detail = error instanceof ApiError ? (error.body as { detail?: unknown } | null)?.detail : null
  return typeof detail === 'string' ? detail : fallback
}

const needProject = () => {
  const { graph, importId } = useWorkspace.getState()
  if (!graph || !importId) throw new Error('No project is open.')
  return { graph, importId }
}

export const useRun = create<RunState>((set, get) => {
  // Every run that is shown, and every close, gets a number. Work that comes back to an older number is dropped.
  let turn = 0

  const load = (shown: string, title: string, script: RunScript, start: boolean) => {
    const { graph } = needProject()
    set({ shown, title, script, player: new SignalPlayer(script, graph.functions.length, graph.links.count), loading: false, step: -1, seenWith: useWorkspace.getState().target })
    clock.load(script.duration)
    if (start) clock.play()
  }

  const begin = async (shown: string, title: string, get_: () => Promise<RunScript>, failed: string) => {
    const mine = ++turn
    clock.pause()
    set({ ...NOTHING, shown, title, loading: true })
    try {
      const script = await get_()
      if (turn !== mine) return
      if (script.steps.length === 0) set({ loading: false, error: NO_STEPS })
      else load(shown, title, script, true)
    } catch (error) {
      if (turn === mine) set({ loading: false, error: explain(error, failed) })
    }
  }

  return {
    ...NOTHING,
    starts: [],
    recordings: [],

    loadLists: async () => {
      const { importId } = useWorkspace.getState()
      if (!importId) return // closed meanwhile
      const [starts, recordings] = await Promise.all([getTourStarts(importId).catch(() => []), listRecordings(importId).catch(() => [])])
      if (useWorkspace.getState().importId === importId) set({ starts, recordings })
    },

    trace: (start, title, task) =>
      begin(task ? `${start} ${task}` : start, title, async () => {
        const { graph, importId } = needProject()
        return scriptOfTour(graph, await getTour(importId, start, task))
      }, 'This trace could not be worked out.'),

    play: (recording) =>
      begin(recording.id, recording.command, async () => {
        const { graph, importId } = needProject()
        const full = await getWholeRecording(importId, recording.id)
        return scriptOfEvents(graph, full.events, full.dropped > 0 ? `${full.dropped} events were not kept.` : null)
      }, 'This recording could not be opened.'),

    watch: async (recording) => {
      const { graph, importId } = needProject()
      const mine = ++turn
      clock.pause()
      set({ ...NOTHING, shown: recording.id, title: recording.command, live: true, building: recording.status === 'building' })
      const events: RecordedEvent[] = []
      let after: string | undefined
      const watching = () => turn === mine
      while (watching()) {
        try {
          const news = await patiently(() => getLiveEvents(importId, recording.id, after))
          if (!watching()) return
          after = news.cursor
          if (get().building !== (news.status === 'building')) set({ building: news.status === 'building' })
          events.push(...news.events.slice(0, MOST_LIVE_EVENTS - events.length))
          if (news.events.length > 0) {
            const script = scriptOfEvents(graph, events)
            const { player } = get()
            if (!player && script.steps.length > 0) {
              load(recording.id, recording.command, script, true)
              clock.live = true
            }
            else if (player) {
              player.extend(script)
              set({ script })
              const behind = clock.time >= clock.duration - 50
              clock.grow(script.duration)
              if (behind) clock.play() // we had shown everything and were waiting for more
            }
          }
          if (!isActive(news.status) && !news.more) break
        } catch (error) {
          if (watching()) set({ live: false, error: explain(error, 'The running program can no longer be followed.') })
          return
        }
        await wait(LIVE_MS)
      }
      if (!watching()) return // another run is shown now: its clock and its state are not ours
      clock.live = false
      set({ live: false, error: get().player ? null : NO_STEPS })
      await get().loadLists()
    },

    stop: async (recording) => {
      try {
        await stopRecording(needProject().importId, recording.id)
      } catch (error) {
        set({ error: explain(error, 'The program could not be stopped.') })
      }
      await get().loadLists()
    },
    remove: async (recording) => {
      try {
        await deleteRecording(needProject().importId, recording.id)
        if (get().shown === recording.id) get().close()
      } catch (error) {
        set({ error: explain(error, 'The recording could not be deleted.') })
      }
      await get().loadLists()
    },
    close: () => {
      turn += 1
      clock.load(0)
      set(NOTHING)
    },
    reset: () => {
      turn += 1
      clock.load(0)
      set({ ...NOTHING, starts: [], recordings: [] })
    },
  }
})

let told = 0
clock.subscribe((time, playing) => {
  const { script, step } = useRun.getState()
  if (!script) return
  const now = performance.now()
  if (playing && now - told < 100) return
  told = now
  const next = stepAt(script, time)
  if (next !== step) useRun.setState({ step: next })
})

/** The last step that has happened at `time`, -1 before the first. */
export function stepAt(script: RunScript, time: number): number {
  let low = 0
  let high = script.steps.length
  while (low < high) {
    const middle = (low + high) >> 1
    if (script.steps[middle].at <= time) low = middle + 1
    else high = middle
  }
  return low - 1
}

/** Go to the next or the previous call, stop there, and look at it. */
export function stepBy(direction: 1 | -1) {
  const { script } = useRun.getState()
  if (!script) return
  clock.pause()
  let at = stepAt(script, clock.time)
  do at += direction
  while (at >= 0 && at < script.steps.length && script.steps[at].kind !== 'call')
  const step = script.steps[at]
  if (!step) return
  clock.seek(step.at + 1)
  lookAlong(step.node)
}

/** Look at a function as part of the run: the details show it, and the stage stays with the run. */
export function lookAlong(node: number) {
  const seenWith: Target = { kind: 'function', index: node }
  useRun.setState({ seenWith })
  useWorkspace.getState().look(seenWith)
}

/** The person looks at the run, and not at something they chose themselves meanwhile. */
export const followsRun = (run: Pick<RunState, 'script' | 'seenWith'>, target: Target) =>
  run.script !== null && (target.kind === 'project' || sameTarget(target, run.seenWith))
