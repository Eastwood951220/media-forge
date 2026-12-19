import { create } from 'zustand'

type TaskListQueryState = {
  keyword: string
  libraryId?: string
  setLibraryId: (id?: string) => void
  setKeyword: (keyword: string) => void
  reset: () => void
}

export const useTaskListQueryStore = create<TaskListQueryState>()((set) => ({
  keyword: '',
  setKeyword: (keyword) => set({ keyword }),
  setLibraryId: (id) => set({ libraryId: id }),
  reset: () => set({ keyword: '', libraryId: undefined }),
}))
