/**
 * The open walkthrough: the tour, the current stop, playing or paused, speed and follow.
 * The store owns the play timer. It is cleared when another flow is opened. Nothing here is
 * saved, and the flow itself is never changed.
 */
import { create } from 'zustand'
import { getTour, getTourStarts } from '../api/imports'
import { reportError } from '../notify/report'
import { useFlowStore } from '../store/flowStore'
import { back, isLast, jump, next, type Place, placeAt, type Speed, stopMs } from './player'
import type { Tour, TourStart } from './types'

interface TourState {
  /** The tour bar is shown (a start point may not be picked yet). */
  open: boolean
  importId: string | null
  starts: TourStart[] | null
  tour: Tour | null
  loading: boolean
  /** Index of the current stop (0-based). */
  at: number
  place: Place | null
  playing: boolean
  speed: Speed
  follow: boolean

  openBar: (importId: string) => Promise<void>
  choose: (start: string) => Promise<void>
  /** Show a tour that is already loaded (tests, or a future recorded run). */
  show: (tour: Tour) => void
  play: () => void
  pause: () => void
  toggle: () => void
  next: () => void
  back: () => void
  /** Jump to stop number n (1-based). */
  jump: (n: number) => void
  restart: () => void
  setSpeed: (speed: Speed) => void
  setFollow: (follow: boolean) => void
  close: () => void
}

const CLOSED = {
  open: false,
  importId: null,
  starts: null,
  tour: null,
  loading: false,
  at: 0,
  place: null,
  playing: false,
}

let timer: ReturnType<typeof setTimeout> | undefined

export const useTourStore = create<TourState>()((set, get) => {
  /** Keep the timer in line with the state: one pending step while playing, none otherwise. */
  function schedule() {
    clearTimeout(timer)
    timer = undefined
    const { tour, at, playing, speed } = get()
    if (!tour || !playing) return
    if (isLast(tour, at)) return set({ playing: false })
    timer = setTimeout(() => {
      const state = get()
      if (state.tour === tour && state.playing) goTo(next(tour, state.at))
    }, stopMs(tour.stops[at], speed))
  }

  function goTo(at: number) {
    const { tour } = get()
    if (!tour) return
    set({ at, place: placeAt(tour, at) })
    schedule()
  }

  return {
    ...CLOSED,
    speed: 1,
    follow: true,

    openBar: async (importId) => {
      if (get().open && get().importId === importId) return
      get().close()
      set({ open: true, importId, loading: true })
      try {
        const starts = await getTourStarts(importId)
        if (get().importId === importId) set({ starts, loading: false })
      } catch (error) {
        if (get().importId === importId) set({ loading: false })
        reportError('Loading the walkthrough start points', error)
      }
    },

    choose: async (start) => {
      const { importId } = get()
      if (!importId) return
      clearTimeout(timer)
      set({ loading: true, playing: false })
      try {
        const tour = await getTour(importId, start)
        if (get().importId === importId) get().show(tour)
      } catch (error) {
        if (get().importId === importId) set({ loading: false })
        reportError('Building the walkthrough', error)
      }
    },

    show: (tour) => {
      clearTimeout(timer)
      set({ open: true, importId: tour.import_id, tour, loading: false, at: 0, place: placeAt(tour, 0), playing: false })
    },

    play: () => {
      const { tour, at } = get()
      if (!tour) return
      if (isLast(tour, at)) set({ at: 0, place: placeAt(tour, 0) })
      set({ playing: true })
      schedule()
    },
    pause: () => {
      set({ playing: false })
      schedule()
    },
    toggle: () => (get().playing ? get().pause() : get().play()),
    next: () => {
      const { tour, at } = get()
      if (tour) goTo(next(tour, at))
    },
    back: () => {
      const { tour, at } = get()
      if (tour) goTo(back(tour, at))
    },
    jump: (n) => {
      const { tour } = get()
      if (tour) goTo(jump(tour, n))
    },
    restart: () => {
      if (get().tour) goTo(0)
    },
    setSpeed: (speed) => {
      set({ speed })
      schedule()
    },
    setFollow: (follow) => set({ follow }),
    close: () => {
      clearTimeout(timer)
      timer = undefined
      set(CLOSED)
    },
  }
})

/** Opening another flow ends the walkthrough. */
useFlowStore.subscribe((state, previous) => {
  if (state.doc.id !== previous.doc.id && useTourStore.getState().open) useTourStore.getState().close()
})
