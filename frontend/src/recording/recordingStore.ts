/**
 * Recorded runs of the open import: the saved list, and the one this screen started (polled
 * while it runs). Starting, stopping and deleting go through here. Nothing about the flow
 * is changed.
 */
import { create } from 'zustand'
import { deleteRecording, getRecording, listRecordings, startRecording, stopRecording } from '../api/recordings'
import { describeError } from '../notify/describeError'
import { reportError } from '../notify/report'
import { useTourStore } from '../tour/tourStore'
import type { Recording, RecordingRequest } from './types'

/** How often a running recording is asked for its state. */
export const POLL_MS = 1000

const COMMAND_KEY = (importId: string) => `pipelens.recording.command.${importId}`

/** The command last used to record this import, or "". */
export function lastCommand(importId: string): string {
  try {
    return localStorage.getItem(COMMAND_KEY(importId)) ?? ''
  } catch {
    return ''
  }
}

function rememberCommand(importId: string, command: string) {
  try {
    localStorage.setItem(COMMAND_KEY(importId), command)
  } catch {
    // Storage may be off; the field is then just empty next time.
  }
}

interface RecordingState {
  /** The import the list belongs to. */
  importId: string | null
  /** Saved recordings, newest first, without events. */
  list: Recording[]
  /** The recording this screen started: while it runs, and its end until dismissed. */
  current: Recording | null
  /** `Date.now()` when `current` was started here, for the elapsed time. */
  startedAt: number | null
  starting: boolean
  /** Why the last start or stop did not work, shown in the dialog. */
  error: string | null

  load: (importId: string) => Promise<void>
  start: (importId: string, request: RecordingRequest) => Promise<boolean>
  stop: () => Promise<void>
  remove: (importId: string, recordingId: string) => Promise<void>
  /** Forget the ended `current`, so the dialog shows its form again. */
  dismiss: () => void
}

let timer: ReturnType<typeof setTimeout> | undefined

export const useRecordingStore = create<RecordingState>()((set, get) => {
  /** Replace or add one recording in the list, newest first. */
  function upsert(recording: Recording) {
    if (get().importId !== recording.import_id) return
    const rest = get().list.filter((r) => r.id !== recording.id)
    set({ list: [recording, ...rest].sort((a, b) => b.started_at.localeCompare(a.started_at)) })
  }

  function poll() {
    clearTimeout(timer)
    timer = setTimeout(async () => {
      const current = get().current
      if (!current || current.status !== 'running') return
      try {
        const fresh = await getRecording(current.import_id, current.id)
        if (get().current?.id !== fresh.id) return
        set({ current: fresh })
        upsert(fresh)
        if (fresh.status === 'running') poll()
      } catch (error) {
        if (get().current?.id !== current.id) return
        reportError('Checking the recording', error)
        poll()
      }
    }, POLL_MS)
  }

  return {
    importId: null,
    list: [],
    current: null,
    startedAt: null,
    starting: false,
    error: null,

    load: async (importId) => {
      if (get().importId !== importId) set({ importId, list: [] })
      try {
        const list = await listRecordings(importId)
        if (get().importId === importId) set({ list })
      } catch (error) {
        reportError('Loading the recordings', error)
      }
    },

    start: async (importId, request) => {
      if (get().starting || get().current?.status === 'running') return false
      set({ starting: true, error: null })
      rememberCommand(importId, request.command)
      try {
        const recording = await startRecording(importId, request)
        if (get().importId !== importId) set({ importId, list: [] })
        set({ current: recording, startedAt: Date.now(), starting: false })
        upsert(recording)
        if (recording.status === 'running') poll()
        return true
      } catch (error) {
        set({ starting: false, error: describeError(error) })
        return false
      }
    },

    stop: async () => {
      const current = get().current
      if (!current || current.status !== 'running') return
      try {
        const stopped = await stopRecording(current.import_id, current.id)
        if (stopped && get().current?.id === stopped.id) {
          set({ current: stopped })
          upsert(stopped)
        }
      } catch (error) {
        set({ error: describeError(error) })
      }
    },

    remove: async (importId, recordingId) => {
      try {
        await deleteRecording(importId, recordingId)
      } catch (error) {
        reportError('Deleting the recording', error)
        return
      }
      set((s) => ({
        list: s.list.filter((r) => r.id !== recordingId),
        current: s.current?.id === recordingId ? null : s.current,
      }))
      const tour = useTourStore.getState()
      if (tour.recordingId === recordingId) tour.chooseGuess()
    },

    dismiss: () => {
      if (get().current?.status === 'running') return
      set({ current: null, startedAt: null, error: null })
    },
  }
})

/** Stop polling and forget everything (tests). */
export function resetRecordings() {
  clearTimeout(timer)
  timer = undefined
  useRecordingStore.setState({ importId: null, list: [], current: null, startedAt: null, starting: false, error: null })
}

const STATUS_WORDS: Record<Recording['status'], string> = {
  running: 'running',
  finished: 'finished',
  timeout: 'time limit',
  stopped: 'stopped',
  failed: 'failed',
  limit: 'event limit',
}

export const statusWord = (status: Recording['status']) => STATUS_WORDS[status]

/** One line about how a recording ended, for the dialog. */
export function statusLine(recording: Recording): string {
  const took = recording.duration_ms !== null ? ` after ${(recording.duration_ms / 1000).toFixed(1)} s` : ''
  const exit = recording.exit_code !== null ? `, exit code ${recording.exit_code}` : ''
  const events = `${recording.event_count} event${recording.event_count === 1 ? '' : 's'} kept`
  switch (recording.status) {
    case 'running':
      return 'Recording…'
    case 'finished':
      return `Finished${took}${exit}. ${events}.`
    case 'timeout':
      return `Stopped at the time limit${took}. ${events}.`
    case 'stopped':
      return `Stopped${took}. ${events}.`
    case 'limit':
      return `Hit the event limit${took}${exit}. ${events}, ${recording.dropped} not kept.`
    case 'failed':
      return `Failed${took}${exit}. ${events}.`
  }
}

/** "9 Dec 2026, 14:03 · python run.py · finished", for the source picker. */
export function describeRecording(recording: Recording): string {
  const date = new Date(recording.started_at)
  const when = Number.isNaN(date.getTime())
    ? recording.started_at
    : date.toLocaleString(undefined, { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })
  return `${when} · ${recording.command} · ${statusWord(recording.status)}`
}
