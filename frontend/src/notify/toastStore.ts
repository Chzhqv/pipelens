/** The short messages in the corner of the screen. */
import { create } from 'zustand'

export interface Toast {
  id: number
  kind: 'error' | 'info'
  message: string
}

const INFO_MS = 4000
let lastId = 0

interface ToastState {
  toasts: Toast[]
  show: (kind: Toast['kind'], message: string) => void
  dismiss: (id: number) => void
  clear: () => void
}

export const useToastStore = create<ToastState>()((set, get) => ({
  toasts: [],
  show: (kind, message) => {
    // The same message twice would only stack up.
    const others = get().toasts.filter((t) => t.message !== message)
    const id = ++lastId
    set({ toasts: [...others, { id, kind, message }].slice(-4) })
    // Errors stay until dismissed; good news goes away by itself.
    if (kind === 'info') setTimeout(() => get().dismiss(id), INFO_MS)
  },
  dismiss: (id) => set({ toasts: get().toasts.filter((t) => t.id !== id) }),
  clear: () => set({ toasts: [] }),
}))
