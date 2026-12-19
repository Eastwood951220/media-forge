import { App } from 'antd'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import TaskListPage from '../TaskListPage'
import { fetchActresses, fetchActressesFromTask } from '@/api/content/actresses'

const navigateMock = vi.fn()
const invalidateQueriesMock = vi.fn()

vi.mock('@tanstack/react-router', () => ({
  useNavigate: () => navigateMock,
}))

vi.mock('@tanstack/react-query', () => ({
  useQueryClient: () => ({ invalidateQueries: invalidateQueriesMock }),
}))

vi.mock('@/api/content/actresses', () => ({
  fetchActresses: vi.fn(),
  fetchActressesFromTask: vi.fn(),
}))

vi.mock('../hooks/useTaskListData', () => ({
  useTaskListData: () => ({
    current: 1,
    pageSize: 20,
    total: 1,
    setCurrent: vi.fn(),
    setPageSize: vi.fn(),
    handleDelete: vi.fn(),
    handleRestart: vi.fn(),
    handleRun: vi.fn(),
    handleRunSubmitted: vi.fn(),
    handleStop: vi.fn(),
    handleToggleSkip: vi.fn(),
    loading: false,
    refreshList: vi.fn(),
    runtimeByTaskId: {},
    taskSnapshotReady: true,
    tasks: [{
      id: 'task-1',
      name: 'Aligned Task',
      is_skip: false,
      urls: [{ id: 'url-1', url: 'https://javdb.com/actors/a', url_type: 'actors', url_name: 'A' }],
    }],
  }),
}))

vi.mock('../hooks/useTaskListRealtime', () => ({ useTaskListRealtime: vi.fn() }))
vi.mock('@/hooks/useRouteActivationRefresh', () => ({ useRouteActivationRefresh: vi.fn() }))
vi.mock('../hooks/useTaskUrlRun', () => ({
  useTaskUrlRun: () => ({
    open: false,
    selectedTask: null,
    submitting: false,
    openTaskUrlRun: vi.fn(),
    closeTaskUrlRun: vi.fn(),
    submitTaskUrlRun: vi.fn(),
  }),
}))

vi.mock('@/stores/useCrawlerRuntimeStore', () => ({
  useCrawlerRuntimeStore: Object.assign(
    (selector: (state: { taskStats: null }) => unknown) => selector({ taskStats: null }),
    { getState: () => ({ upsertTaskRuntime: vi.fn() }) },
  ),
}))

vi.mock('../useTaskListQueryStore', () => ({
  useTaskListQueryStore: (selector: (state: { keyword: string; setKeyword: () => void }) => unknown) => (
    selector({ keyword: '', setKeyword: vi.fn() })
  ),
}))

vi.mock('@/components/common', () => ({
  MetricGrid: () => null,
}))

vi.mock('../components/TaskListCards', () => ({
  default: (props: {
    tasks: { id: string }[]
    onFetchActresses: (task: { id: string }) => void
    actressProfileIdByTaskId?: Record<string, string>
  }) => (
    <button type="button" onClick={() => props.onFetchActresses(props.tasks[0])}>
      {props.actressProfileIdByTaskId?.[props.tasks[0].id] ? '查看女优资料' : '获取女优资料'}
    </button>
  ),
}))

vi.mock('../components/BatchTaskCreateDrawer', () => ({ default: () => null }))
vi.mock('../components/TaskUrlRunModal', () => ({ default: () => null }))
vi.mock('../components/TemporaryTaskModal', () => ({ default: () => null }))

describe('TaskListPage actress detail navigation', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    vi.mocked(fetchActresses).mockResolvedValue({
      items: [],
      total: 0,
      page: 1,
      limit: 40,
      total_pages: 1,
    })
    vi.mocked(fetchActressesFromTask).mockResolvedValue({
      matched: true,
      profiles: [{
        id: 'actress-1',
        display_name: '测试女优',
        source_task_ids: ['task-1'],
        source_task_url_ids: ['url-1'],
      }],
      candidates: [],
      message: '已获取女优资料',
    } as never)
  })

  it('navigates to the acquired actress detail when the action is clicked again', async () => {
    render(<App><TaskListPage /></App>)
    const button = screen.getByRole('button', { name: '获取女优资料' })

    fireEvent.click(button)
    await waitFor(() => expect(fetchActressesFromTask).toHaveBeenCalledTimes(1))
    expect(fetchActressesFromTask).toHaveBeenCalledWith({
      task_id: 'task-1',
      task_url_id: 'url-1',
      avjoho_url: undefined,
    })

    const viewButton = await screen.findByRole('button', { name: '查看女优资料' })
    fireEvent.click(viewButton)
    await waitFor(() => expect(navigateMock).toHaveBeenCalledWith({
      to: '/content/actresses/$id',
      params: { id: 'actress-1' },
    }))
    expect(fetchActressesFromTask).toHaveBeenCalledTimes(1)
  })

  it('finds an existing actress profile and navigates without fetching again', async () => {
    vi.mocked(fetchActresses).mockResolvedValue({
      items: [{
        id: 'actress-existing',
        display_name: '已有女优',
        source_task_ids: ['task-1'],
        source_task_url_ids: ['url-1'],
      }],
      total: 1,
      page: 1,
      limit: 40,
      total_pages: 1,
    } as never)
    render(<App><TaskListPage /></App>)

    fireEvent.click(await screen.findByRole('button', { name: '查看女优资料' }))

    await waitFor(() => expect(navigateMock).toHaveBeenCalledWith({
      to: '/content/actresses/$id',
      params: { id: 'actress-existing' },
    }))
    expect(fetchActressesFromTask).not.toHaveBeenCalled()
  })
})
