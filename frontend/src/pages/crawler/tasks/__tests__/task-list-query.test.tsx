import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, renderHook, waitFor } from '@testing-library/react'
import type { PropsWithChildren } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { getCrawlTasks } from '@/api/crawler/crawlTask'
import { useTaskListData } from '../hooks/useTaskListData'
import { useCrawlerRuntimeStore } from '@/stores/useCrawlerRuntimeStore'
import { useTaskListQueryStore } from '../useTaskListQueryStore'

vi.mock('@/api/crawler/crawlTask', () => ({
  deleteCrawlTask: vi.fn(),
  getCrawlTasks: vi.fn(),
  updateCrawlTask: vi.fn(),
}))

vi.mock('@/api/crawler/crawlerRun', () => ({
  restartCrawlerRun: vi.fn(),
  runCrawlTask: vi.fn(),
  stopCrawlerRun: vi.fn(),
}))

function wrapper({ children }: PropsWithChildren) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>
}

const taskRow = {
  id: 'task-1',
  name: 'Test Task',
  storage_location: '/storage',
  is_skip: false,
  urls: [{ id: 'url-1', position: 1, url: 'https://example.com', url_type: 'actors', has_magnet: false, has_chinese_sub: false, url_name: null }],
}

describe('useTaskListData', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    sessionStorage.clear()
    useCrawlerRuntimeStore.getState().reset()
    useTaskListQueryStore.getState().reset()
  })

  it('loads static task rows with one list request and reads runtime from the store', async () => {
    vi.mocked(getCrawlTasks).mockResolvedValue({ rows: [taskRow], total: 1, page: 1, size: 20 } as never)
    useCrawlerRuntimeStore.getState().replaceTaskRuntimeSnapshot({
      tasks: [{ task_id: taskRow.id, runtime_status: 'running', latest_run_id: 'run-1', last_run_at: null, state_updated_at: '2026-08-13T09:00:00Z' }],
      stats: { total: 1, idle: 0, running: 1, queued: 0, stopped: 0 },
    })

    const { result } = renderHook(() => useTaskListData(), { wrapper })

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.total).toBe(1)
    expect(result.current.runtimeByTaskId[taskRow.id].runtime_status).toBe('running')
    expect(getCrawlTasks).toHaveBeenCalledTimes(1)
  })

  it('sends trimmed crawler task keyword with list params', async () => {
    vi.mocked(getCrawlTasks).mockResolvedValue({ rows: [], total: 0, page: 1, size: 20 } as never)
    act(() => useTaskListQueryStore.getState().setKeyword(' prestige '))

    const { result } = renderHook(() => useTaskListData(), { wrapper })

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(getCrawlTasks).toHaveBeenCalledWith(expect.objectContaining({ keyword: 'prestige' }))
  })

  it('omits keyword from list params when the store keyword is blank', async () => {
    vi.mocked(getCrawlTasks).mockResolvedValue({ rows: [], total: 0, page: 1, size: 20 } as never)

    const { result } = renderHook(() => useTaskListData(), { wrapper })

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(getCrawlTasks).toHaveBeenCalledWith(
      expect.objectContaining({ page: 1, size: 20 }),
    )
    expect(getCrawlTasks).not.toHaveBeenCalledWith(expect.objectContaining({ keyword: expect.anything() }))
  })

  it('resets the page to 1 when the crawler task keyword changes', async () => {
    vi.mocked(getCrawlTasks).mockResolvedValue({ rows: [], total: 0, page: 1, size: 20 } as never)

    const { result } = renderHook(() => useTaskListData(), { wrapper })
    await waitFor(() => expect(result.current.loading).toBe(false))

    act(() => result.current.setCurrent(3))
    expect(result.current.current).toBe(3)

    act(() => useTaskListQueryStore.getState().setKeyword('prestige'))

    await waitFor(() => expect(result.current.current).toBe(1))
    expect(getCrawlTasks).toHaveBeenCalledWith(expect.objectContaining({ keyword: 'prestige' }))
  })

  it('resets pagination and passes library filtering with the keyword', async () => {
    vi.mocked(getCrawlTasks).mockResolvedValue({
      rows: [], total: 0, page: 1, size: 20, jellyfin_library_options: [{ id: 'one', name: '库一' }],
    })
    act(() => useTaskListQueryStore.getState().setKeyword('test'))
    const { result } = renderHook(() => useTaskListData(), { wrapper })
    await waitFor(() => expect(result.current.libraryOptions).toEqual([{ id: 'one', name: '库一' }]))
    act(() => result.current.setCurrent(3))
    act(() => useTaskListQueryStore.getState().setLibraryId('one'))
    await waitFor(() => expect(getCrawlTasks).toHaveBeenLastCalledWith({
      page: 1, size: 20, keyword: 'test', jellyfin_library_id: 'one',
    }))
    expect(result.current.current).toBe(1)
  })

  it('keeps pagination when the task list hook is mounted again', async () => {
    vi.mocked(getCrawlTasks).mockResolvedValue({ rows: [], total: 80, page: 1, size: 20 } as never)

    const { result, unmount } = renderHook(() => useTaskListData(), { wrapper })
    await waitFor(() => expect(result.current.loading).toBe(false))

    act(() => {
      result.current.setCurrent(3)
      result.current.setPageSize(40)
    })
    await waitFor(() => expect(getCrawlTasks).toHaveBeenCalledWith(expect.objectContaining({ page: 3, size: 40 })))

    unmount()
    const remounted = renderHook(() => useTaskListData(), { wrapper })

    await waitFor(() => expect(remounted.result.current.current).toBe(3))
    expect(remounted.result.current.pageSize).toBe(40)
    expect(getCrawlTasks).toHaveBeenLastCalledWith(expect.objectContaining({ page: 3, size: 40 }))
  })
})
