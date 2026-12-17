/** Is the backend answering? */
import { create } from 'zustand'
import { getHealth } from '../../shared/api/client'
import { describeError } from '../notify/describeError'

interface BackendState {
  status: 'checking' | 'ok' | 'down'
  /** Why it is down. */
  reason: string
  /** Ask again. Resolves to true when the backend answers. */
  check: () => Promise<boolean>
  markDown: (reason: string) => void
}

export const useBackendStore = create<BackendState>()((set) => ({
  status: 'checking',
  reason: '',
  check: async () => {
    set({ status: 'checking' })
    try {
      const health = await getHealth()
      if (health.status !== 'ok') throw new Error('The health check did not say ok.')
      set({ status: 'ok', reason: '' })
      return true
    } catch (error) {
      set({ status: 'down', reason: describeError(error) })
      return false
    }
  },
  markDown: (reason) => set({ status: 'down', reason }),
}))
