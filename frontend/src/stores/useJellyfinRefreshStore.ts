import { create } from 'zustand'

// MovieList keeps its own page state instead of a TanStack Query cache.
export const useJellyfinRefreshStore = create<{ revision: number; notify: () => void }>()((set) => ({
  revision: 0,
  notify: () => set((state) => ({ revision: state.revision + 1 })),
}))
