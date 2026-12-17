/** Which dialogs are open. Shared so the toolbar and the empty canvas can both open them. */
import { create } from 'zustand'

interface UiState {
  importOpen: boolean
  openImport: () => void
  closeImport: () => void
}

export const useUiStore = create<UiState>()((set) => ({
  importOpen: false,
  openImport: () => set({ importOpen: true }),
  closeImport: () => set({ importOpen: false }),
}))
